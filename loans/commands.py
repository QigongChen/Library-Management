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
