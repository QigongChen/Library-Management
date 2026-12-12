from datetime import timedelta

from accounts.clock import beijing_time
from catalog.models import BookCopy
from students.models import Student
from students.policies import borrow_eligibility
from library_core.commands import Mutation
from library_core.errors import DomainError, invalid
from library_core.serialization import MAX_ID
from .models import Loan


def identifiers(payload):
    if set(payload) != {'copy_id', 'student_id'}:
        raise invalid('仅接受copy_id及student_id。')
    for field, value in payload.items():
        if type(value) is not int or not 0 < value <= MAX_ID:
            raise invalid('ID必须为正整数。', field=field)
    return payload


def resources(payload, alias):
    copy = BookCopy.objects.using(alias).filter(pk=payload['copy_id'], is_effective=True).first()
    student = Student.objects.using(alias).filter(pk=payload['student_id'], is_effective=True).first()
    if copy is None or student is None:
        raise DomainError('NOT_FOUND', '实体册或学生不存在或已失效。', status=404)
    return copy, student


def versions_for(copy, student):
    return {f'COPY:{copy.pk}': copy.version, f'STUDENT:{student.pk}': student.version}


class Borrow:
    def validate(self, payload):
        return identifiers(payload)

    def apply(self, payload, expected_versions, identity):
        copy, student = resources(payload, 'default')
        current = versions_for(copy, student)
        if set(expected_versions) != set(current):
            raise invalid('必须提供所选实体册和学生的两个版本。', field='expected_versions')
        if expected_versions != current:
            raise DomainError('STALE_VERSION', '资料已变化，请刷新并重新确认。', status=409)
        if copy.condition != 'GOOD' or Loan.objects.using('default').filter(copy=copy, status='ACTIVE').exists():
            raise DomainError('COPY_UNAVAILABLE', '此实体册当前不可借。', status=409)
        today = beijing_time(identity.occurred_at).date()
        active = list(Loan.objects.using('default').filter(student=student, status='ACTIVE')
                      .values('status', 'due_on'))
        eligibility = borrow_eligibility(active, today)
        if eligibility['borrow_block_code']:
            raise DomainError(eligibility['borrow_block_code'],
                              eligibility['borrow_eligibility_message'], status=409)
        loan = Loan.objects.using('default').create(copy=copy, student=student,
            borrowed_on=today, due_on=today + timedelta(days=14))
        copy.version += 1
        copy.save(using='default', update_fields=['version'])
        student.version += 1
        student.save(using='default', update_fields=['version'])
        fields = {'copy_id': copy.pk, 'student_id': student.pk, 'borrowed_on': today.isoformat(),
            'due_on': loan.due_on.isoformat(), 'renew_count': 0, 'status': 'ACTIVE',
            'ended_at': None, 'return_condition': None, 'damage_note': None}
        return Mutation(after_fields={f'LOAN:{loan.pk}': fields},
            resources=(('COPY', copy.pk), ('STUDENT', student.pk)),
            affected_ids={'copy_ids': [copy.pk], 'student_ids': [student.pk], 'loan_ids': [loan.pk]},
            versions=dict(versions_for(copy, student), **{f'LOAN:{loan.pk}': 1}),
            message=f'借出成功。借出日：{today.isoformat()}；到期日：{loan.due_on.isoformat()}。')


def resource_identifier(payload, field='loan_id'):
    value = payload.get(field)
    if set(payload) != {field} or type(value) is not int or not 0 < value <= MAX_ID:
        raise invalid(f'仅接受正整数{field}。', field=field)
    return payload


def loan_resource(payload, alias):
    loan = Loan.objects.using(alias).select_related('copy', 'student').filter(pk=payload['loan_id'], copy__is_effective=True, student__is_effective=True).first()
    if loan is None:
        raise DomainError('NOT_FOUND', '借阅不存在或资料已失效。', status=404)
    return loan


def loan_versions(loan):
    return dict(versions_for(loan.copy, loan.student), **{f'LOAN:{loan.pk}': loan.version})


def validate_versions(expected, current, message):
    if set(expected) != set(current):
        raise invalid(message, field='expected_versions')
    if expected != current:
        raise DomainError('STALE_VERSION', '资料已变化，请刷新并重新确认。', status=409)


def renewal_eligibility(loan, active, today):
    code, message = None, '当前可续借一次。'
    if loan.status != 'ACTIVE':
        code, message = 'ALREADY_ENDED', '此借阅已结束，不能续借。'
    elif loan.renew_count:
        code, message = 'RENEW_NOT_ALLOWED', '此借阅已续借一次，不能再次续借。'
    elif any(item['due_on'] < today for item in active):
        code, message = 'OVERDUE_BLOCKED', '学生存在当前逾期借阅，请先处理逾期。'
    return {'can_renew': code is None, 'renew_block_code': code, 'renew_eligibility_message': message}


class Renew:
    validate = staticmethod(resource_identifier)

    def apply(self, payload, expected_versions, identity):
        loan = loan_resource(payload, 'default')
        validate_versions(expected_versions, loan_versions(loan), '必须提供借阅、实体册和学生的三个版本。')
        active = list(Loan.objects.using('default').filter(student_id=loan.student_id, status='ACTIVE').values('due_on'))
        eligibility = renewal_eligibility(loan, active, beijing_time(identity.occurred_at).date())
        if not eligibility['can_renew']:
            raise DomainError(eligibility['renew_block_code'], eligibility['renew_eligibility_message'], status=409)
        key = f'LOAN:{loan.pk}'
        before = {'due_on': loan.due_on.isoformat(), 'renew_count': loan.renew_count}
        loan.due_on += timedelta(days=7)
        loan.renew_count = 1
        loan.version += 1
        loan.save(using='default', update_fields=['due_on', 'renew_count', 'version'])
        for resource in (loan.copy, loan.student):
            resource.version += 1
            resource.save(using='default', update_fields=['version'])
        return Mutation(before_fields={key: before}, after_fields={key: {'due_on': loan.due_on.isoformat(), 'renew_count': 1}},
            resources=(('COPY', loan.copy_id), ('STUDENT', loan.student_id)),
            affected_ids={'copy_ids': [loan.copy_id], 'student_ids': [loan.student_id], 'loan_ids': [loan.pk]},
            versions=loan_versions(loan), message=f'续借成功。新到期日：{loan.due_on.isoformat()}。')


def return_eligibility(loan):
    if loan.status != Loan.Status.ACTIVE:
        return 'ALREADY_ENDED', '此借阅已结束，不能再次归还。'
    if loan.copy.condition == BookCopy.Condition.LOST:
        return 'COPY_UNAVAILABLE', '遗失册不能办理归还。'
    return None, '当前可办理归还。'


class Return:
    def validate(self, payload):
        if set(payload) - {'loan_id', 'return_condition', 'damage_note'}:
            raise invalid('归还仅接受借阅编号、归还状况和破损备注。')
        resource_identifier({'loan_id': payload.get('loan_id')})
        condition = payload.get('return_condition')
        if condition not in (BookCopy.Condition.GOOD, BookCopy.Condition.DAMAGED):
            raise invalid('请选择完好或破损。', field='return_condition')
        note = payload.get('damage_note', '')
        if type(note) is not str:
            raise invalid('破损备注必须为文本。', field='damage_note')
        if '\x00' in note:
            raise invalid('破损备注不能包含空字符。', field='damage_note')
        note = note.strip()
        if condition == BookCopy.Condition.DAMAGED and not note:
            raise invalid('破损归还必须填写备注。', field='damage_note')
        if len(note) > 1000:
            raise invalid('去除首尾空白后，破损备注最多1000字符。', field='damage_note')
        return dict(payload, damage_note=note or None)

    def apply(self, payload, expected_versions, identity):
        loan = loan_resource(payload, 'default')
        copy, student = loan.copy, loan.student
        validate_versions(expected_versions, loan_versions(loan), '必须提供借阅、实体册和学生的三个版本。')
        code, message = return_eligibility(loan)
        if code:
            raise DomainError(code, message, status=409)

        loan_key = f'LOAN:{loan.pk}'
        copy_key = f'COPY:{copy.pk}'
        prior = {'status': loan.status, 'ended_at': None,
                 'return_condition': loan.return_condition, 'damage_note': loan.damage_note}
        updates = {'status': str(Loan.Status.RETURNED), 'ended_at': identity.occurred_at,
                   'return_condition': payload['return_condition'], 'damage_note': payload['damage_note']}
        changed = {field: value for field, value in updates.items() if value != prior[field]}
        before = {loan_key: {field: prior[field] for field in changed}}
        after = {loan_key: dict(changed, ended_at=identity.occurred_at.isoformat())}
        for field, value in changed.items():
            setattr(loan, field, value)
        loan.version += 1
        loan.save(using='default', update_fields=[*changed, 'version'])

        copy_fields = ['version']
        if copy.condition != payload['return_condition']:
            before[copy_key] = {'condition': copy.condition}
            copy.condition = payload['return_condition']
            after[copy_key] = {'condition': copy.condition}
            copy_fields.append('condition')
        copy.version += 1
        copy.save(using='default', update_fields=copy_fields)
        student.version += 1
        student.save(using='default', update_fields=['version'])
        return Mutation(before_fields=before, after_fields=after,
            resources=(('COPY', copy.pk), ('STUDENT', student.pk)),
            affected_ids={'copy_ids': [copy.pk], 'student_ids': [student.pk], 'loan_ids': [loan.pk]},
            versions=loan_versions(loan), message='归还成功。')


def mark_lost_eligibility(loan):
    if loan.status != Loan.Status.ACTIVE:
        return 'ALREADY_ENDED', '此借阅已结束，不能登记遗失。'
    if loan.copy.condition == BookCopy.Condition.LOST:
        return 'COPY_UNAVAILABLE', '此实体册已登记遗失。'
    return None, '确认遗失后结束此笔借阅，实体册将不可借且不可修复。'


class MarkLost:
    validate = staticmethod(resource_identifier)

    def apply(self, payload, expected_versions, identity):
        loan = loan_resource(payload, 'default')
        validate_versions(expected_versions, loan_versions(loan), '必须提供借阅、实体册和学生的三个版本。')
        code, message = mark_lost_eligibility(loan)
        if code:
            raise DomainError(code, message, status=409)
        loan_key, copy_key = f'LOAN:{loan.pk}', f'COPY:{loan.copy_id}'
        before = {loan_key: {'status': loan.status, 'ended_at': loan.ended_at},
                  copy_key: {'condition': loan.copy.condition}}
        loan.status = str(Loan.Status.LOST)
        loan.ended_at = identity.occurred_at
        loan.version += 1
        loan.save(using='default', update_fields=['status', 'ended_at', 'version'])
        loan.copy.condition = str(BookCopy.Condition.LOST)
        loan.copy.version += 1
        loan.copy.save(using='default', update_fields=['condition', 'version'])
        loan.student.version += 1
        loan.student.save(using='default', update_fields=['version'])
        return Mutation(before_fields=before,
            after_fields={loan_key: {'status': loan.status, 'ended_at': loan.ended_at.isoformat()},
                          copy_key: {'condition': loan.copy.condition}},
            resources=(('COPY', loan.copy_id), ('STUDENT', loan.student_id)),
            affected_ids={'copy_ids': [loan.copy_id], 'student_ids': [loan.student_id], 'loan_ids': [loan.pk]},
            versions=loan_versions(loan), message='遗失登记成功，借阅已结束。')


def repair_resource(payload, alias):
    copy = BookCopy.objects.using(alias).filter(pk=payload['copy_id'], is_effective=True).first()
    if copy is None:
        raise DomainError('NOT_FOUND', '实体册不存在或已失效。', status=404)
    return copy


def repair_eligibility(copy, has_active_loan):
    if copy.condition != BookCopy.Condition.DAMAGED:
        return 'COPY_UNAVAILABLE', '仅破损册可登记修复。'
    if has_active_loan:
        return 'COPY_UNAVAILABLE', '实体册仍在借，不能登记修复。'
    return None, '当前可登记修复。'


class Repair:
    def validate(self, payload):
        return resource_identifier(payload, 'copy_id')

    def apply(self, payload, expected_versions, identity):
        copy = repair_resource(payload, 'default')
        key = f'COPY:{copy.pk}'
        validate_versions(expected_versions, {key: copy.version}, '必须提供该实体册的版本。')
        has_active_loan = Loan.objects.using('default').filter(copy=copy, status=Loan.Status.ACTIVE).exists()
        code, message = repair_eligibility(copy, has_active_loan)
        if code:
            raise DomainError(code, message, status=409)

        before = {key: {'condition': copy.condition}}
        copy.condition = str(BookCopy.Condition.GOOD)
        copy.version += 1
        copy.save(using='default', update_fields=['condition', 'version'])
        return Mutation(before_fields=before, after_fields={key: {'condition': copy.condition}},
            resources=(('COPY', copy.pk),),
            affected_ids={'copy_ids': [copy.pk], 'student_ids': [], 'loan_ids': []},
            versions={key: copy.version}, message='修复登记成功。')
