from catalog.queries import project_copy
from students.policies import project_student, loan_projection_source
from .commands import identifiers, resources, versions_for
from .models import Loan


def borrow_form(filters, account, instant, today):
    copy, student = resources(identifiers(filters), 'read')
    active_id = Loan.objects.using('read').filter(copy=copy, status='ACTIVE').values_list('pk', flat=True).first()
    facts = list(loan_projection_source([student.pk], today))
    return {'as_of': instant.isoformat(), 'today': today.isoformat(),
        'copy': project_copy(copy, active_id), 'student': project_student(student, facts, today),
        'versions': versions_for(copy, student)}
