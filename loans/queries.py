from datetime import timedelta

from catalog.queries import project_copy
from students.policies import project_student, loan_projection_source
from .commands import (identifiers, loan_resource, loan_versions, renewal_eligibility,
                       repair_eligibility, repair_resource, resource_identifier, resources,
                       return_eligibility, mark_lost_eligibility, versions_for)
from .models import Loan


def borrow_form(filters, account, instant, today):
    copy, student = resources(identifiers(filters), 'read')
    active_id = Loan.objects.using('read').filter(copy=copy, status='ACTIVE').values_list('pk', flat=True).first()
    facts = list(loan_projection_source([student.pk], today))
    return {'as_of': instant.isoformat(), 'today': today.isoformat(),
        'copy': project_copy(copy, active_id), 'student': project_student(student, facts, today),
        'versions': versions_for(copy, student)}


def project_loan(loan, facts, active_id, instant, today):
    return {'as_of': instant.isoformat(), 'today': today.isoformat(),
        'loan_id': loan.pk, 'status': loan.status, 'borrowed_on': loan.borrowed_on.isoformat(),
        'due_on': loan.due_on.isoformat(), 'copy': project_copy(loan.copy, active_id),
        'student': project_student(loan.student, facts, today), 'versions': loan_versions(loan)}


def project_renewal(loan, facts, active, instant, today):
    facts = [fact for fact in facts if fact['student_id'] == loan.student_id]
    try:
        new_due = (loan.due_on + timedelta(days=7)).isoformat()
    except OverflowError:
        new_due = None
    return {**project_loan(loan, facts, active.get(loan.copy_id), instant, today),
        'new_due_on': new_due, 'renew_count': loan.renew_count,
        **renewal_eligibility(loan, facts, today)}


def renew_form(filters, account, instant, today):
    loan = loan_resource(resource_identifier(filters), 'read')
    facts = loan_projection_source([loan.student_id], today)
    active = dict(Loan.objects.using('read').filter(copy_id=loan.copy_id, status='ACTIVE').values_list('copy_id', 'pk'))
    return project_renewal(loan, facts, active, instant, today)


def current_loan_id(copy_id):
    return Loan.objects.using('read').filter(copy_id=copy_id, status=Loan.Status.ACTIVE).values_list('pk', flat=True).first()


def return_form(filters, account, instant, today):
    loan = loan_resource(resource_identifier(filters), 'read')
    facts = loan_projection_source([loan.student_id], today)
    result = project_loan(loan, facts, current_loan_id(loan.copy_id), instant, today)
    code, message = return_eligibility(loan)
    return dict(result, can_return=code is None, return_block_code=code, return_eligibility_message=message)


def mark_lost_form(filters, account, instant, today):
    loan = loan_resource(resource_identifier(filters), 'read')
    facts = loan_projection_source([loan.student_id], today)
    result = project_loan(loan, facts, current_loan_id(loan.copy_id), instant, today)
    code, message = mark_lost_eligibility(loan)
    return dict(result, can_mark_lost=code is None, mark_lost_block_code=code,
                mark_lost_eligibility_message=message)


def repair_form(filters, account, instant, today):
    copy = repair_resource(resource_identifier(filters, 'copy_id'), 'read')
    active_id = current_loan_id(copy.pk)
    code, message = repair_eligibility(copy, active_id is not None)
    return {'as_of': instant.isoformat(), 'today': today.isoformat(), 'copy': project_copy(copy, active_id),
        'versions': {f'COPY:{copy.pk}': copy.version}, 'can_repair': code is None,
        'repair_block_code': code, 'repair_eligibility_message': message}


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
            resource_identifier({field: filters[field]}, field)
            records = records.filter(**{field: filters[field]})
    for field, lookup in {'copy_code':'copy__copy_code', 'title':'copy__title', 'class_name':'student__class_name', 'student_no':'student__student_no', 'name':'student__name'}.items():
        if field in filters:
            from catalog.validation import text_field as catalog_text
            from students.policies import text_field as student_text
            value = catalog_text(filters[field], field, optional=True) if field in ('copy_code', 'title') else student_text(filters[field], field)
            if value:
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
        item.update(ended_at=loan.ended_at.isoformat() if loan.ended_at else None, return_condition=loan.return_condition, damage_note=loan.damage_note, is_overdue=loan.status == 'ACTIVE' and loan.due_on < today, overdue_days=max((today-loan.due_on).days,0) if loan.status == 'ACTIVE' else 0, can_return=return_eligibility(loan)[0] is None)
        items.append(item)
        item['can_mark_lost'] = mark_lost_eligibility(loan)[0] is None
    return {'as_of': instant.isoformat(), 'today': today.isoformat(), 'items': items, 'total': total, 'page': page, 'page_size': size}
