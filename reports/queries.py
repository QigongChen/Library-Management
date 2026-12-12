from catalog.models import BookCopy
from catalog.validation import positive_page, text_field as copy_text
from library_core.errors import invalid
from loans.models import Loan
from students.policies import text_field as student_text


FILTER_LOOKUPS = {
    'class_name': 'student__class_name',
    'student_no': 'student__student_no',
    'name': 'student__name__contains',
    'copy_code': 'copy__copy_code',
    'title': 'copy__title__contains',
}


def overdue(filters, account, instant, today):
    """Materialize each currently overdue loan in the caller's read snapshot."""
    if set(filters) - (set(FILTER_LOOKUPS) | {'page', 'page_size'}):
        raise invalid('未知筛选字段。')
    page = positive_page(filters.get('page', 1), 'page')
    size = min(positive_page(filters.get('page_size', 20), 'page_size'), 100)
    records = Loan.objects.using('read').filter(
        status=Loan.Status.ACTIVE, due_on__lt=today,
        copy__is_effective=True, student__is_effective=True)
    for field, lookup in FILTER_LOOKUPS.items():
        raw = filters.get(field, '')
        value = copy_text(raw, field, optional=True) if field in ('copy_code', 'title') else student_text(raw, field)
        if '\x00' in value:
            raise invalid('筛选条件不能包含空字符。', field=field)
        if value:
            records = records.filter(**{lookup: value})
    total = records.count()
    selected = list(records.select_related('copy', 'student').order_by('due_on', 'id')[(page - 1) * size:page * size])
    items = [{
        'loan_id': loan.pk, 'copy_id': loan.copy_id,
        'copy_code': loan.copy.copy_code, 'title': loan.copy.title,
        'student_id': loan.student_id, 'class_name': loan.student.class_name,
        'student_no': loan.student.student_no, 'name': loan.student.name,
        'due_on': loan.due_on.isoformat(), 'overdue_days': (today - loan.due_on).days,
    } for loan in selected]
    return {'as_of': instant.isoformat(), 'today': today.isoformat(), 'items': items,
            'total': total, 'page': page, 'page_size': size}


def dashboard(filters, account, instant, today):
    """Project the four inventory values from the caller's single read snapshot."""
    if filters:
        raise invalid('统计查询不接受筛选字段。')
    copies = BookCopy.objects.using('read').filter(is_effective=True)
    active = Loan.objects.using('read').filter(
        status=Loan.Status.ACTIVE, copy__is_effective=True, student__is_effective=True)
    return {'as_of': instant.isoformat(), 'today': today.isoformat(),
            'total_copies': copies.count(),
            'available_copies': copies.filter(condition=BookCopy.Condition.GOOD).exclude(
                pk__in=active.values('copy_id')).count(),
            'on_loan_copies': active.count(),
            'overdue_loans': active.filter(due_on__lt=today).count()}
