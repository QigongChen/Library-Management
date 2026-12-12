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


def project_renewal(loan, facts, active, instant, today):
    from datetime import timedelta
    from .commands import renewal_versions, renewal_eligibility
    facts = [fact for fact in facts if fact['student_id'] == loan.student_id]
    try:
        new_due = (loan.due_on + timedelta(days=7)).isoformat()
    except OverflowError:
        new_due = None
    return {'as_of': instant.isoformat(), 'today': today.isoformat(),
        'loan_id': loan.pk, 'status': loan.status, 'borrowed_on': loan.borrowed_on.isoformat(),
        'due_on': loan.due_on.isoformat(), 'new_due_on': new_due,
        'renew_count': loan.renew_count, 'copy': project_copy(loan.copy, active.get(loan.copy_id)),
        'student': project_student(loan.student, facts, today), 'versions': renewal_versions(loan),
        **renewal_eligibility(loan, facts, today)}


def renew_form(filters, account, instant, today):
    from .commands import loan_identifier, renewal_resources
    loan = renewal_resources(loan_identifier(filters), 'read')
    facts = loan_projection_source([loan.student_id], today)
    active = dict(Loan.objects.using('read').filter(copy_id=loan.copy_id, status='ACTIVE').values_list('copy_id', 'pk'))
    return project_renewal(loan, facts, active, instant, today)


def loans(filters, account, instant, today):
    from library_core.errors import invalid
    from catalog.validation import positive_page
    if set(filters) - {'page', 'page_size', 'student_id', 'copy_id', 'status', 'copy_code', 'title', 'class_name', 'student_no', 'name'}:
        raise invalid('未知筛选字段。')
    page = positive_page(filters.get('page', 1), 'page')
    size = min(positive_page(filters.get('page_size', 20), 'page_size'), 100)
    records = Loan.objects.using('read').filter(copy__is_effective=True, student__is_effective=True)
    for field in ('student_id', 'copy_id'):
        if field in filters:
            from .commands import loan_identifier
            loan_identifier({'loan_id': filters[field]})
            records = records.filter(**{field: filters[field]})
    for field, lookup in {'copy_code':'copy__copy_code', 'title':'copy__title', 'class_name':'student__class_name', 'student_no':'student__student_no', 'name':'student__name'}.items():
        if field in filters:
            from catalog.validation import text_field as catalog_text
            from students.policies import text_field as student_text
            value = catalog_text(filters[field], field, optional=True) if field in ('copy_code', 'title') else student_text(filters[field], field)
            records = records.filter(**{lookup + ('__contains' if field in ('title','name') else ''): value})
    if filters.get('status'):
        if filters['status'] not in Loan.Status.values:
            raise invalid('借阅状态无效。')
        records = records.filter(status=filters['status'])
    total = records.count()
    selected = list(records.select_related('copy', 'student').order_by('-id')[(page-1)*size:page*size])
    facts = loan_projection_source([loan.student_id for loan in selected], today)
    active = dict(Loan.objects.using('read').filter(copy_id__in=[loan.copy_id for loan in selected], status='ACTIVE').values_list('copy_id', 'pk'))
    items = []
    for loan in selected:
        item = project_renewal(loan, facts, active, instant, today)
        item.update({key: item['copy'][key] for key in ('copy_id','copy_code','title')})
        item.update({key: item['student'][key] for key in ('student_id','class_name','student_no','name')})
        item.update(ended_at=loan.ended_at.isoformat() if loan.ended_at else None, return_condition=loan.return_condition, damage_note=loan.damage_note, is_overdue=loan.status == 'ACTIVE' and loan.due_on < today, overdue_days=max((today-loan.due_on).days,0) if loan.status == 'ACTIVE' else 0)
        items.append(item)
    return {'as_of': instant.isoformat(), 'today': today.isoformat(), 'items': items, 'total': total, 'page': page, 'page_size': size}
