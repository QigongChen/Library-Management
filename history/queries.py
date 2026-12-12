"""Materialized audit history, read exclusively inside the query boundary."""
from datetime import date, datetime
from accounts.clock import beijing_time
from catalog.models import BookCopy
from students.models import Student
from catalog.validation import positive_page, text_field as copy_text_field
from students.policies import text_field as student_text_field
from library_core.errors import invalid
from library_core.models import Operation, OperationResource, UndoRecord
from library_core.serialization import loads_object


def history(filters, account, instant, today):
    allowed = {'copy_code', 'title', 'class_name', 'student_no', 'name', 'page', 'page_size'}
    if set(filters) - allowed:
        raise invalid('未知筛选字段。')
    page = positive_page(filters.get('page', 1), 'page')
    size = min(positive_page(filters.get('page_size', 20), 'page_size'), 100)
    validated = {}
    for field in ('copy_code', 'title'):
        if field in filters:
            validated[field] = copy_text_field(filters[field], field, optional=True)
    for field in ('class_name', 'student_no', 'name'):
        if field in filters:
            validated[field] = student_text_field(filters[field], field)
    records = Operation.objects.using('read').all()
    for model, kind, fields in [(BookCopy, 'COPY', ('copy_code', 'title')), (Student, 'STUDENT', ('class_name', 'student_no', 'name'))]:
        criteria = {}
        for field in fields:
            value = validated.get(field, '')
            if value:
                criteria[field + ('__contains' if field in ('title', 'name') else '')] = value
        if criteria:
            ids = model.objects.using('read').filter(**criteria).values('pk')
            operations = OperationResource.objects.using('read').filter(resource_type=kind, resource_id__in=ids).values('operation_id')
            records = records.filter(pk__in=operations)
    total = records.count()
    selected = list(records.select_related('account').order_by('-id')[(page-1)*size:page*size])
    ids = [op.pk for op in selected]
    resources = {}
    for resource in OperationResource.objects.using('read').filter(operation_id__in=ids):
        resources.setdefault(resource.operation_id, {})[resource.resource_type] = resource.resource_id
    copies = {c.pk: c for c in BookCopy.objects.using('read').filter(pk__in=[r['COPY'] for r in resources.values() if 'COPY' in r])}
    students = {s.pk: s for s in Student.objects.using('read').filter(pk__in=[r['STUDENT'] for r in resources.values() if 'STUDENT' in r])}
    undos = {u.target_operation_id: u for u in UndoRecord.objects.using('read').filter(target_operation_id__in=ids)}
    # Replay immutable field snapshots in operation order, including UNDO
    # restoration snapshots. Never infer old facts from the mutable Loan row.
    historical = {}
    states = {}
    if ids:
        copy_ids = [r['COPY'] for r in resources.values() if 'COPY' in r]
        candidate_ids = OperationResource.objects.using('read').filter(resource_type='COPY', resource_id__in=copy_ids).values('operation_id')
        for event in Operation.objects.using('read').filter(id__lte=max(ids), id__in=candidate_ids).order_by('id').iterator():
            before_event = loads_object(event.before_fields)
            after_event = loads_object(event.after_fields)
            for key in dict(before_event, **after_event):
                if not key.startswith('LOAN:'):
                    continue
                old = dict(states.get(key, {}), **before_event.get(key, {}))
                new = dict(old, **after_event.get(key, {}))
                states[key] = new
                if event.pk in ids:
                    historical[event.pk] = (old, new)
    items = []
    for op in selected:
        related = resources.get(op.pk, {})
        before, after = loads_object(op.before_fields), loads_object(op.after_fields)
        loan_keys = [key for key in dict(before, **after) if key.startswith('LOAN:')]
        undo = undos.get(op.pk)
        item = dict(operation_id=op.pk, kind=op.kind, copy_id=related.get('COPY'), student_id=related.get('STUDENT'), loan_id=int(loan_keys[0].split(':')[1]) if loan_keys else None,
            input=loads_object(op.input), before_fields=before, after_fields=after,
            occurred_at=beijing_time(op.occurred_at).isoformat(), account_name=op.account.get_username(),
            operator_name=op.operator_name, operator_student_no=op.operator_student_no,
            is_undone=undo is not None, undo_record=None)
        if undo:
            item['undo_record'] = dict(undo_operation_id=undo.undo_operation_id, reason=undo.reason, occurred_at=beijing_time(undo.occurred_at).isoformat(), operator_name=undo.operator_name, operator_student_no=undo.operator_student_no)
        copy, student = copies.get(item['copy_id']), students.get(item['student_id'])
        item['current_copy'] = {f: getattr(copy, f) for f in ('copy_code', 'title', 'is_effective')} if copy else None
        item['current_student'] = {f: getattr(student, f) for f in ('class_name', 'student_no', 'name', 'is_effective')} if student else None
        old, new = historical.get(op.pk, ({}, {}))
        ended = new.get('ended_at')
        ended_on = beijing_time(datetime.fromisoformat(ended)).date() if ended else None
        due = date.fromisoformat(new['due_on']) if new.get('due_on') else None
        item.update(borrowed_on=new.get('borrowed_on'), before_due_on=old.get('due_on'),
                    due_on=new.get('due_on'), ended_at=ended,
                    returned_on=ended_on.isoformat() if ended_on and new.get('status') == 'RETURNED' else None,
                    end_method=new.get('status') if new.get('status') in ('RETURNED', 'LOST') else None,
                    return_condition=new.get('return_condition'), damage_note=new.get('damage_note'),
                    was_overdue=bool(ended_on and due and ended_on > due))
        items.append(item)
    return dict(as_of=instant.isoformat(), today=today.isoformat(), items=items, total=total, page=page, page_size=size)
