"""The UNDO command: restore one operation's business fields from its snapshot.

Undo is not "replay the inverse command". It never re-runs BORROW/RETURN/REPAIR
eligibility, which would re-judge by today's date; it restores exactly the
business fields the target recorded in ``before_fields``. Undoing a 12-15
return therefore yields an overdue loan, not a return today.

The dependency search and the restoration trial are re-run on ``default`` inside
execute's own IMMEDIATE transaction (see ``history.undo.evaluate``), so a preview
never authorises a submission and a concurrent write can only lose on versions,
on the undo relation or on the SQLite lock. The target operation, its snapshots
and its receipt are never modified; only current business rows and resource
version counters move forward.
"""
from datetime import date, datetime

from catalog.models import BookCopy
from library_core.commands import Mutation
from library_core.errors import DomainError, invalid
from library_core.models import UndoRecord
from library_core.serialization import MAX_ID
from loans.models import Loan
from students.models import Student
from .undo import REASONS, evaluate

KIND_LABELS = {'BORROW': '借出', 'RENEW': '续借', 'RETURN': '归还',
               'MARK_LOST': '登记遗失', 'REPAIR': '修复',
               'REGISTER_COPY': '图书建档', 'REGISTER_STUDENT': '学生建档'}
# Contract codes only: a shape failure is INVALID_INPUT, contract violations keep
# their own 409/404 codes. Nothing new is invented here.
VIOLATION_ERRORS = {
    'COPY_ALREADY_ON_LOAN': ('COPY_UNAVAILABLE', 409),
    'COPY_ON_LOAN': ('COPY_UNAVAILABLE', 409),
    'COPY_UNAVAILABLE': ('COPY_UNAVAILABLE', 409),
    'STUDENT_LIMIT_REACHED': ('LIMIT_REACHED', 409),
    'COPY_INACTIVE': ('NOT_FOUND', 404),
    'STUDENT_INACTIVE': ('NOT_FOUND', 404),
    'LOAN_MISSING': ('NOT_FOUND', 404),
    'EFFECTIVE_REFERENCE': ('DEPENDENCY_EXISTS', 409),
}


def undo_payload(payload):
    """Validate ``{target_operation_id, reason}`` without touching the database."""
    if set(payload) != {'target_operation_id', 'reason'}:
        raise invalid('撤销仅接受目标操作编号与撤销原因。')
    target_operation_id = payload['target_operation_id']
    if type(target_operation_id) is not int or not 0 < target_operation_id <= MAX_ID:
        raise invalid('目标操作编号必须为正整数。', field='target_operation_id')
    reason = payload['reason']
    if type(reason) is not str:
        raise invalid('撤销原因必须为文本。', field='reason')
    if '\x00' in reason:
        raise invalid('撤销原因不能包含空字符。', field='reason')
    reason = reason.strip()
    if not reason:
        raise invalid('请填写撤销原因。', field='reason')
    if len(reason) > 1000:
        raise invalid('去除首尾空白后，撤销原因最多1000字符。', field='reason')
    return {'target_operation_id': target_operation_id, 'reason': reason}


class Undo:
    def validate(self, payload):
        return undo_payload(payload)

    def apply(self, prepared, expected_versions, identity):
        evaluation = evaluate(prepared['target_operation_id'], 'default', expected_versions)
        _reject(evaluation)
        return _restore(evaluation, prepared['reason'])


def _reject(evaluation):
    """Turn the shared judgment into contract errors, nothing else."""
    code = evaluation.code
    if code is None:
        return
    if code == 'ALREADY_UNDONE':
        raise DomainError('ALREADY_UNDONE', REASONS[code], status=409)
    if code == 'BLOCKED':
        raise DomainError('DEPENDENCY_EXISTS', REASONS[code], status=409,
                          blocking_operation_ids=[item['operation_id']
                                                  for item in evaluation.blocking])
    if code == 'VIOLATES_RULES':
        mapped, status = VIOLATION_ERRORS.get(evaluation.violations[0]['code'],
                                              ('COPY_UNAVAILABLE', 409))
        message = '；'.join(dict.fromkeys(item['message'] for item in evaluation.violations))
        raise DomainError(mapped, message, status=status)
    # UNDO_NOT_REVERSIBLE / NOT_UNDOABLE_KIND / UNSUPPORTED_SCHEMA / UNSUPPORTED_SNAPSHOT
    raise invalid(REASONS[code])


def _restore(evaluation, reason):
    target = evaluation.operation
    before = evaluation.before
    loan = _row(Loan, evaluation.loan_id)
    copy = _row(BookCopy, evaluation.copy_id)
    student = _row(Student, evaluation.student_id)
    if target.kind in ('BORROW', 'RENEW', 'RETURN', 'MARK_LOST') and loan is None:
        raise DomainError('NOT_FOUND', '借阅记录不存在，无法恢复在借。', status=404)
    undo_before, undo_after = {}, {}
    loan_key = f'LOAN:{loan.pk}' if loan is not None else None
    copy_key = f'COPY:{copy.pk}' if copy is not None else None
    student_key = f'STUDENT:{student.pk}' if student is not None else None
    if target.kind == 'BORROW':
        # The loan never ended, so voiding it keeps ended_at empty.
        _apply_row(undo_before, undo_after, loan_key, loan,
                   {'status': str(Loan.Status.VOIDED)})
    elif target.kind == 'RENEW':
        snapshot = _snapshot(before, loan_key, ('due_on', 'renew_count'))
        _apply_row(undo_before, undo_after, loan_key, loan,
                   {'due_on': _as_date(snapshot['due_on']),
                    'renew_count': _as_count(snapshot['renew_count'])})
    elif target.kind in ('RETURN', 'MARK_LOST'):
        prior = before.get(loan_key) or {}
        _apply_row(undo_before, undo_after, loan_key, loan, {
            'status': str(Loan.Status.ACTIVE), 'ended_at': None,
            'return_condition': prior.get('return_condition'),
            'damage_note': prior.get('damage_note')})
        condition = (before.get(copy_key) or {}).get('condition')
        if condition is not None:
            _apply_row(undo_before, undo_after, copy_key, copy,
                       {'condition': _as_condition(condition)})
    elif target.kind == 'REPAIR':
        _apply_row(undo_before, undo_after, copy_key, copy,
                   {'condition': _as_condition(_snapshot(before, copy_key, ('condition',))['condition'])})
    elif target.kind in ('REGISTER_COPY', 'REGISTER_STUDENT'):
        # Archiving restores the row to ineffective; a first registration has an
        # empty before snapshot and only flips the flag, a re-registration also
        # puts back the corrected fields it recorded.
        registration_key = copy_key if target.kind == 'REGISTER_COPY' else student_key
        row = copy if target.kind == 'REGISTER_COPY' else student
        if row is None:
            raise DomainError('NOT_FOUND', '资料不存在，无法撤销建档。', status=404)
        values = {'is_effective': False}
        snapshot = before.get(registration_key)
        for field in ('title', 'author') if target.kind == 'REGISTER_COPY' else ('name',):
            if isinstance(snapshot, dict) and field in snapshot:
                values[field] = snapshot[field]
        _apply_row(undo_before, undo_after, registration_key, row, values)

    versions = {}
    for prefix, row in (('LOAN', loan), ('COPY', copy), ('STUDENT', student)):
        if row is None:
            continue
        key = f'{prefix}:{row.pk}'
        row.version += 1
        row.save(using='default', update_fields=sorted({*undo_after.get(key, {}), 'version'}))
        versions[key] = row.version

    def link(operation, identity):
        # execute has already created the UNDO Operation and its resource rows;
        # the unique target OneToOne is the last line against a double undo.
        UndoRecord.objects.using('default').create(
            target_operation_id=target.pk, undo_operation=operation, reason=reason,
            account_id=identity.account_id, operator_id=identity.operator_id,
            operator_name=identity.operator_name,
            operator_student_no=identity.operator_student_no,
            occurred_at=identity.occurred_at)

    return Mutation(
        before_fields=undo_before, after_fields=undo_after,
        resources=tuple((relation.resource_type, relation.resource_id)
                        for relation in evaluation.relations),
        affected_ids={'copy_ids': [copy.pk] if copy is not None else [],
                      'student_ids': [student.pk] if student is not None else [],
                      'loan_ids': [loan.pk] if loan is not None else []},
        versions=versions,
        message=f'已撤销操作 #{target.pk}（{KIND_LABELS[target.kind]}）：{_brief(reason)}',
        after_create=link)


def _brief(reason):
    return reason if len(reason) <= 100 else reason[:100] + '…'


def _row(model, pk):
    if pk is None:
        return None
    return model.objects.using('default').filter(pk=pk).first()


def _apply_row(before_out, after_out, key, row, values):
    """Record only the fields the target actually changed, then set them."""
    old, new = {}, {}
    for name, value in values.items():
        current = getattr(row, name)
        if _json(current) == _json(value):
            continue
        old[name] = _json(current)
        new[name] = _json(value)
        setattr(row, name, value)
    if new:
        before_out[key], after_out[key] = old, new


def _json(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def _snapshot(before, key, fields):
    values = before.get(key) if key is not None else None
    if not isinstance(values, dict) or any(field not in values for field in fields):
        raise invalid('操作快照缺少可恢复的业务字段，拒绝恢复。')
    return values


def _as_date(value):
    try:
        if type(value) is not str:
            raise ValueError()
        return date.fromisoformat(value)
    except ValueError:
        raise invalid('操作快照的到期日无效，拒绝恢复。') from None


def _as_count(value):
    if type(value) is not int or value not in (0, 1):
        raise invalid('操作快照的续借次数无效，拒绝恢复。')
    return value


def _as_condition(value):
    if value not in BookCopy.Condition.values:
        raise invalid('操作快照的实体册册况无效，拒绝恢复。')
    return value
