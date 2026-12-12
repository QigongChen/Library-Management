from library_core.errors import invalid
from .models import BookCopy
from .validation import positive_page, text_field


def project_copy(copy, current_loan_id=None):
    """Project a copy with active borrowing from the same read snapshot."""
    reasons = [reason for reason in ('LOST', 'DAMAGED') if copy.condition == reason]
    if current_loan_id is not None:
        reasons.append('ON_LOAN')
    return {'copy_id': copy.pk, 'copy_code': copy.copy_code, 'title': copy.title,
            'author': copy.author, 'condition': copy.condition, 'version': copy.version,
            'is_available': not reasons, 'unavailable_reasons': reasons,
            'current_loan_id': current_loan_id}


def copies(filters, account, instant, today):
    if set(filters) - {'copy_code', 'title', 'page', 'page_size'}:
        raise invalid('未知筛选字段。')
    page = positive_page(filters.get('page', 1), 'page')
    page_size = min(positive_page(filters.get('page_size', 20), 'page_size'), 100)
    records = BookCopy.objects.using('read').filter(is_effective=True)
    for field in ('copy_code', 'title'):
        value = text_field(filters.get(field, ''), field, optional=True)
        if value:
            records = records.filter(**{field if field == 'copy_code' else 'title__contains': value})
    total = records.count()
    start = (page - 1) * page_size
    from loans.models import Loan
    selected = list(records.order_by('-id')[start:start + page_size])
    active = dict(Loan.objects.using('read').filter(copy_id__in=[c.pk for c in selected], status='ACTIVE').values_list('copy_id', 'pk'))
    items = [project_copy(copy, active.get(copy.pk)) for copy in selected]
    return {'as_of': instant.isoformat(), 'today': today.isoformat(), 'items': items,
            'total': total, 'page': page, 'page_size': page_size}
