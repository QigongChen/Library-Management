"""Undo judgment: later dependencies plus restored-state invariants.

Nothing here writes a row, bumps a version, issues a receipt or creates an undo
record. Every historical fact is read from immutable operation snapshots and
resource relations; current rows are only used to test whether the restored
state would still satisfy the three invariants.

The judgment is parameterised by database alias. The read-only preview reads
through ``read``; the UNDO command re-runs the same judgment on ``default``
inside its own IMMEDIATE transaction, passing the caller's expected versions, so
a preview never authorises a later submission.
"""
from dataclasses import dataclass

from django.db.models import Q

from accounts.clock import beijing_time
from catalog.models import BookCopy
from loans.models import Loan
from loans.references import effective_references
from students.models import Student
from students.policies import ACTIVE_LOAN_LIMIT
from library_core.errors import DomainError, invalid
from library_core.models import Operation, OperationResource, UndoRecord
from library_core.serialization import MAX_ID, loads_object

UNDOABLE_KINDS = ('BORROW', 'RENEW', 'RETURN', 'MARK_LOST', 'REPAIR',
                  'REGISTER_COPY', 'REGISTER_STUDENT')
SNAPSHOT_VERSION = 1
LOAN_KINDS = ('BORROW', 'RENEW', 'RETURN', 'MARK_LOST')
COPY_KINDS = ('BORROW', 'RETURN', 'MARK_LOST', 'REPAIR', 'REGISTER_COPY')
STUDENT_KINDS = ('BORROW', 'RETURN', 'MARK_LOST', 'REGISTER_STUDENT')
# Registrations are the two kinds whose restore is "archive the row", not "undo a loan".
REGISTRATION_KINDS = ('REGISTER_COPY', 'REGISTER_STUDENT')

REASONS = {
    'UNDO_NOT_REVERSIBLE': '撤销操作本身不可撤销。',
    'NOT_UNDOABLE_KIND': '该操作类型不在逐笔撤销范围内。',
    'ALREADY_UNDONE': '该操作已被撤销，不能重复撤销。',
    'UNSUPPORTED_SCHEMA': '无法识别的快照版本，拒绝恢复。',
    'UNSUPPORTED_SNAPSHOT': '操作快照缺少可恢复的借阅或实体册信息。',
    'BLOCKED': '存在共享同一资源且未被撤销的后续操作，请先逐笔撤销它们。',
    'VIOLATES_RULES': f'恢复后不符合同册唯一在借、学生{ACTIVE_LOAN_LIMIT}册上限或实体册册况限制。',
    'CAN_UNDO': f'未发现后续依赖；恢复后仍满足同册唯一在借、{ACTIVE_LOAN_LIMIT}册上限与册况限制。',
}


@dataclass(frozen=True)
class Evaluation:
    """One target's immutable facts, its current versions and the judgment.

    ``code`` is the preview's cannot-undo code (``None`` means undoable).
    ``blocking`` and ``violations`` are already ordered/materialized so both the
    JSON preview and the command read exactly the same decision.
    """
    operation: Operation
    relations: tuple
    copy_id: object
    student_id: object
    loan_id: object
    before: object
    after: object
    undo_record: object
    versions: dict
    code: object
    blocking: list
    violations: list


def undo_preview(filters, account, instant, today):
    if set(filters) != {'operation_id'}:
        raise invalid('撤销预览仅接受 operation_id。')
    evaluation = evaluate(filters['operation_id'], 'read')
    target = evaluation.operation
    code = evaluation.code
    return {
        'as_of': instant.isoformat(), 'today': today.isoformat(),
        'operation_id': target.pk, 'kind': target.kind,
        'occurred_at': beijing_time(target.occurred_at).isoformat(),
        'schema_version': target.schema_version,
        'copy_id': evaluation.copy_id, 'student_id': evaluation.student_id,
        'loan_id': evaluation.loan_id,
        'can_undo': code is None, 'cannot_undo_code': code,
        'cannot_undo_message': REASONS[code] if code is not None else REASONS['CAN_UNDO'],
        'blocking_operations': evaluation.blocking, 'violations': evaluation.violations,
        'undo_record': _undo_record(evaluation.undo_record),
        'versions': evaluation.versions,
        'resources': _resources(evaluation.copy_id, evaluation.student_id,
                                evaluation.blocking, 'read'),
    }


def evaluate(operation_id, alias, expected_versions=None):
    """Judge one target on ``alias``.

    ``expected_versions is None`` is the read-only preview: resource versions are
    reported but never compared. The write command passes the caller's versions
    and gets this order: target identity and snapshot shape (unknown id, UNDO,
    non-undoable kind, already undone, bad schema) → resource existence →
    versions → dependency → trial. Identity comes first deliberately: a replay
    against a target that is already undone must answer ALREADY_UNDONE instead of
    masking it with a stale version the caller can only fix by re-previewing.
    Everything after the shape checks follows the contract order, so a version
    conflict outranks a dependency or a trial violation.
    """
    if type(operation_id) is not int or not 0 < operation_id <= MAX_ID:
        raise invalid('操作编号必须为正整数。', field='operation_id')
    target = Operation.objects.using(alias).filter(pk=operation_id).first()
    if target is None:
        raise DomainError('NOT_FOUND', '未找到该操作。', status=404)
    relations = tuple(OperationResource.objects.using(alias).filter(operation_id=target.pk))
    copy_id = _relation(relations, 'COPY')
    student_id = _relation(relations, 'STUDENT')
    before, after = _snapshots(target)
    loan_id = _loan_id(before, after)
    undo_record = UndoRecord.objects.using(alias).filter(target_operation_id=target.pk).first()
    versions = _versions(copy_id, student_id, loan_id, alias)
    code = _shape_code(target, copy_id, student_id, loan_id, before, after, undo_record)
    blocking, violations = [], []
    if code is None:
        if expected_versions is not None:
            _require_rows(copy_id, student_id, loan_id, versions)
            _check_versions(expected_versions, versions)
        blocking = _blocking(target, relations, alias)
        if blocking:
            code = 'BLOCKED'
        else:
            violations = _violations(target.kind, copy_id, student_id, loan_id, before, alias)
            if violations:
                code = 'VIOLATES_RULES'
    return Evaluation(target, relations, copy_id, student_id, loan_id, before, after,
                      undo_record, versions, code, blocking, violations)


def _relation(relations, resource_type):
    return next((relation.resource_id for relation in relations
                 if relation.resource_type == resource_type), None)


def _snapshots(target):
    try:
        return loads_object(target.before_fields), loads_object(target.after_fields)
    except DomainError:
        return None, None


def _loan_id(before, after):
    for snapshot in (after, before):
        if not snapshot:
            continue
        for key in snapshot:
            if key.startswith('LOAN:') and key[5:].isdigit() and int(key[5:]) > 0:
                return int(key[5:])
    return None


def _undo_record(record):
    if record is None:
        return None
    return dict(undo_operation_id=record.undo_operation_id, reason=record.reason,
                occurred_at=beijing_time(record.occurred_at).isoformat(),
                operator_name=record.operator_name,
                operator_student_no=record.operator_student_no)


def _shape_code(target, copy_id, student_id, loan_id, before, after, undo_record):
    """Everything that makes a target unrestorable regardless of current rows."""
    if target.kind == 'UNDO':
        return 'UNDO_NOT_REVERSIBLE'
    if target.kind not in UNDOABLE_KINDS:
        return 'NOT_UNDOABLE_KIND'
    if undo_record is not None:
        return 'ALREADY_UNDONE'
    if target.schema_version != SNAPSHOT_VERSION:
        return 'UNSUPPORTED_SCHEMA'
    if before is None or after is None:
        return 'UNSUPPORTED_SNAPSHOT'
    if ((target.kind in LOAN_KINDS and loan_id is None)
            or (target.kind in COPY_KINDS and copy_id is None)
            or (target.kind in STUDENT_KINDS and student_id is None)):
        return 'UNSUPPORTED_SNAPSHOT'
    return None


def _require_rows(copy_id, student_id, loan_id, versions):
    """Resource existence before versions, as the command contract requires."""
    if copy_id is not None and f'COPY:{copy_id}' not in versions:
        raise DomainError('NOT_FOUND', '实体册不存在，无法恢复。', status=404)
    if student_id is not None and f'STUDENT:{student_id}' not in versions:
        raise DomainError('NOT_FOUND', '学生资料不存在，无法恢复。', status=404)
    if loan_id is not None and f'LOAN:{loan_id}' not in versions:
        raise DomainError('NOT_FOUND', '借阅记录不存在，无法恢复在借。', status=404)


def _check_versions(expected_versions, versions):
    if set(expected_versions) != set(versions):
        missing = sorted(set(versions) - set(expected_versions))
        extra = sorted(set(expected_versions) - set(versions))
        detail = []
        if missing:
            detail.append('缺少 ' + '、'.join(missing))
        if extra:
            detail.append('多余 ' + '、'.join(extra))
        raise invalid('必须提供该操作涉及的每个资源版本（' + '；'.join(detail) + '）。',
                      field='expected_versions')
    if any(expected_versions[key] != version for key, version in versions.items()):
        raise DomainError('STALE_VERSION', '资料已变化，请刷新并重新确认。', status=409)


def _blocking(target, relations, alias):
    """Later effective operations sharing a COPY or STUDENT resource, by id desc."""
    condition = None
    for relation in relations:
        clause = Q(resource_type=relation.resource_type, resource_id=relation.resource_id)
        condition = clause if condition is None else condition | clause
    if condition is None:
        return []
    shared_keys = {(r.resource_type, r.resource_id) for r in relations}
    candidate_ids = set(OperationResource.objects.using(alias).filter(condition).filter(
        operation_id__gt=target.pk).values_list('operation_id', flat=True))
    if not candidate_ids:
        return []
    undone_ids = set(UndoRecord.objects.using(alias).filter(
        target_operation_id__in=candidate_ids).values_list('target_operation_id', flat=True))
    operations = list(Operation.objects.using(alias).filter(
        pk__in=candidate_ids).exclude(kind='UNDO').order_by('-id'))
    wanted = [op.pk for op in operations if op.pk not in undone_ids]
    per_operation = {}
    if wanted:
        for row in OperationResource.objects.using(alias).filter(operation_id__in=wanted):
            per_operation.setdefault(row.operation_id, []).append(
                dict(resource_type=row.resource_type, resource_id=row.resource_id))
    items = []
    for op in operations:
        if op.pk in undone_ids:
            continue
        shared = [resource for resource in per_operation.get(op.pk, [])
                  if (resource['resource_type'], resource['resource_id']) in shared_keys]
        items.append(dict(operation_id=op.pk, kind=op.kind,
                          occurred_at=beijing_time(op.occurred_at).isoformat(),
                          shared_resources=sorted(f"{resource['resource_type']}:{resource['resource_id']}"
                                                  for resource in shared)))
    return items


def _violations(kind, copy_id, student_id, loan_id, before, alias):
    """Trial the restored state against snapshots and current rows."""
    if kind in REGISTRATION_KINDS:
        return _registration_restoration(kind, copy_id, student_id, alias)
    if kind in ('RETURN', 'MARK_LOST'):
        return _active_restoration(copy_id, student_id, loan_id, before, alias)
    if kind == 'REPAIR':
        copy = BookCopy.objects.using(alias).filter(pk=copy_id).values('is_effective').first()
        if copy is None or not copy['is_effective']:
            return [dict(code='COPY_INACTIVE', message='实体册已失效，不能恢复为破损。')]
        if Loan.objects.using(alias).filter(copy_id=copy_id, status='ACTIVE').exists():
            return [dict(code='COPY_ON_LOAN',
                         message='该实体册仍有在借借阅，不能恢复为破损。')]
    return []


def _registration_restoration(kind, copy_id, student_id, alias):
    """A registration may only be archived while no live loan points at the row."""
    referenced = effective_references(alias=alias, **(
        {'copy_id': copy_id} if kind == 'REGISTER_COPY' else {'student_id': student_id}))
    if referenced:
        resource = '实体册' if kind == 'REGISTER_COPY' else '学生资料'
        return [dict(code='EFFECTIVE_REFERENCE',
                     message=f'该{resource}仍有未撤销的借阅（含已归还、遗失），不能撤销建档；请先逐笔撤销相关借阅。')]
    return []


def _restored_condition(before, copy_id, current):
    """The copy condition the restore itself would leave behind."""
    snapshot = (before or {}).get(f'COPY:{copy_id}') or {}
    return snapshot.get('condition', current)


def _active_restoration(copy_id, student_id, loan_id, before, alias):
    violations = []
    if not Loan.objects.using(alias).filter(pk=loan_id).exists():
        return [dict(code='LOAN_MISSING', message='借阅记录不存在，无法恢复在借。')]
    copy = BookCopy.objects.using(alias).filter(
        pk=copy_id).values('condition', 'is_effective').first()
    if copy is None or not copy['is_effective']:
        violations.append(dict(code='COPY_INACTIVE',
                               message='实体册不存在或已失效，不能恢复在借。'))
    elif _restored_condition(before, copy_id, copy['condition']) != 'GOOD':
        violations.append(dict(code='COPY_UNAVAILABLE',
                               message='实体册当前不是完好状态，不能恢复在借。'))
    student = Student.objects.using(alias).filter(pk=student_id).values('is_effective').first()
    if student is None or not student['is_effective']:
        violations.append(dict(code='STUDENT_INACTIVE',
                               message='学生资料已失效，不能恢复在借。'))
    if Loan.objects.using(alias).filter(
            copy_id=copy_id, status='ACTIVE').exclude(pk=loan_id).exists():
        violations.append(dict(code='COPY_ALREADY_ON_LOAN',
                               message='同一实体册已有其他在借借阅，恢复会导致重复在借。'))
    others = Loan.objects.using(alias).filter(
        student_id=student_id, status='ACTIVE').exclude(pk=loan_id).count()
    if others + 1 > ACTIVE_LOAN_LIMIT:
        violations.append(dict(code='STUDENT_LIMIT_REACHED',
                               message=f'该学生恢复后将超过{ACTIVE_LOAN_LIMIT}册在借上限。'))
    return violations


def _versions(copy_id, student_id, loan_id, alias):
    versions = {}
    if copy_id is not None:
        row = BookCopy.objects.using(alias).filter(pk=copy_id).values('version').first()
        if row:
            versions[f'COPY:{copy_id}'] = row['version']
    if student_id is not None:
        row = Student.objects.using(alias).filter(pk=student_id).values('version').first()
        if row:
            versions[f'STUDENT:{student_id}'] = row['version']
    if loan_id is not None:
        row = Loan.objects.using(alias).filter(pk=loan_id).values('version').first()
        if row:
            versions[f'LOAN:{loan_id}'] = row['version']
    return versions


def _resources(copy_id, student_id, blocking, alias):
    keys = set()
    if copy_id is not None:
        keys.add(('COPY', copy_id))
    if student_id is not None:
        keys.add(('STUDENT', student_id))
    for item in blocking:
        for key in item['shared_resources']:
            kind, _, identifier = key.partition(':')
            keys.add((kind, int(identifier)))
    resources = {}
    copy_ids = [pk for kind, pk in keys if kind == 'COPY']
    student_ids = [pk for kind, pk in keys if kind == 'STUDENT']
    if copy_ids:
        for row in BookCopy.objects.using(alias).filter(pk__in=copy_ids).values(
                'pk', 'copy_code', 'title', 'condition', 'is_effective'):
            resources[f"COPY:{row['pk']}"] = dict(
                copy_code=row['copy_code'], title=row['title'],
                condition=row['condition'], is_effective=row['is_effective'])
    if student_ids:
        for row in Student.objects.using(alias).filter(pk__in=student_ids).values(
                'pk', 'class_name', 'student_no', 'name', 'is_effective'):
            resources[f"STUDENT:{row['pk']}"] = dict(
                class_name=row['class_name'], student_no=row['student_no'],
                name=row['name'], is_effective=row['is_effective'])
    return resources
