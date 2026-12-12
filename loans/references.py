"""One definition of "this resource is still referenced by a live loan".

A registration may only be undone (and the same entity only re-registered) while
no loan with a status other than VOIDED points at the resource. Registration undo,
re-registration and the read-only preview all ask this module, so they can never
disagree about what "no effective reference" means.
"""
from .models import Loan


def effective_references(copy_id=None, student_id=None, alias='default'):
    conditions = {}
    if copy_id is not None:
        conditions['copy_id'] = copy_id
    if student_id is not None:
        conditions['student_id'] = student_id
    if not conditions:
        raise ValueError('effective_references requires copy_id or student_id')
    return Loan.objects.using(alias).exclude(status=Loan.Status.VOIDED).filter(**conditions).exists()
