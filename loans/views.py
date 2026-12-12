from datetime import date, datetime, timedelta
from urllib.parse import urlencode
import sqlite3

from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.db import DatabaseError, OperationalError
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from accounts.clock import beijing_time
from accounts.forms import OperatorSelectionForm
from accounts.guards import AuthenticationRequired
from accounts.operator_context import OperatorRequired, build_operator_context
from library_core.commands import execute
from library_core.errors import DomainError, invalid
from library_core.queries import query
from library_core.serialization import dumps, request_uuid
from .forms import BorrowForm, html_id


COPY_LABELS = {'GOOD': '完好', 'DAMAGED': '破损', 'LOST': '遗失', 'ON_LOAN': '已借出'}


def display_time(result):
    return beijing_time(datetime.fromisoformat(result['as_of'])).strftime('%Y-%m-%d %H:%M:%S')


def failure(request, error, form=None):
    if error.code == 'AUTH_REQUIRED':
        return redirect_to_login(request.get_full_path())
    fields = [(key, value) for key, values in request.POST.lists()
              if key != 'csrfmiddlewaretoken' for value in values]
    try:
        attempted_id = request_uuid(request.POST.get('request_id'))
    except DomainError:
        attempted_id = None
    context = {'error': error, 'submitted_fields': fields, 'attempted_id': attempted_id,
               'records_query': getattr(request.resolver_match, 'url_name', None) == 'loan-records', 'retry_url': request.get_full_path(), 'renewal': getattr(request.resolver_match, 'url_name', None) == 'loan-renew'}
    if form is not None:
        labels = {'copy_id': '实体册编号', 'student_id': '学生编号',
                  'loan_id': '借阅编号', 'request_id': '请求号', 'expected_versions': '资源版本'}
        context['validation_errors'] = [(labels.get(field, field), messages)
                                        for field, messages in form.errors.items()]
    if request.method == 'POST' and error.code == 'OPERATOR_REQUIRED':
        context['operator_form'] = OperatorSelectionForm(request.POST)
        context['submitted_fields'] = [(key, value) for key, value in fields if key != 'operator_id']
        try:
            return render(request, 'loans/error.html', context, status=error.status)
        except DatabaseError:
            # Choice rendering can itself hit a locked/failed database. Retain
            # the complete original payload without querying choices again.
            context.pop('operator_form')
            context['submitted_fields'] = fields
            context['operator_choices_unavailable'] = True
    return render(request, 'loans/error.html', context, status=error.status)


@never_cache
@login_required
@require_http_methods(['GET', 'POST'])
def loans(request):
    try:
        return get_loans(request) if request.method == 'GET' else post_loans(request)
    except (AuthenticationRequired, OperatorRequired) as error:
        return failure(request, DomainError(error.code, error.message, field_errors=error.field_errors))
    except DomainError as error:
        return failure(request, error)
    except DatabaseError as error:
        code = getattr(error.__cause__, 'sqlite_errorcode', None)
        busy = isinstance(error, OperationalError) and code is not None and code & 0xff in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
        return failure(request, DomainError('BUSY' if busy else 'INTERNAL_ERROR',
            '暂未完成，请保留原请求号重试。', status=503 if busy else 500, retryable=busy))


def get_loans(request):
    if any(len(request.GET.getlist(key)) != 1 for key in request.GET):
        raise invalid('参数不可重复。')
    filters = request.GET.dict()
    if 'student_id' in filters and 'copy_id' not in filters:
        raise invalid('请先选择实体册。')
    copy_id = html_id(filters.pop('copy_id')) if 'copy_id' in filters else None
    student_id = html_id(filters.pop('student_id')) if 'student_id' in filters else None
    if copy_id is not None and student_id is not None:
        if filters:
            raise invalid('确认页不接受额外参数。')
        result = query('borrow_form', {'copy_id': copy_id, 'student_id': student_id}, request.user)
        form = BorrowForm(initial={'copy_id': copy_id, 'student_id': student_id,
                                   'expected_versions': dumps(result['versions'])})
        return render(request, 'loans/confirm.html', {'snapshot': result, 'form': form,
            'display_time': display_time(result),
            'copy_condition': COPY_LABELS[result['copy']['condition']],
            'copy_reasons': [COPY_LABELS[reason] for reason in result['copy']['unavailable_reasons']],
            'estimated_due': (date.fromisoformat(result['today']) + timedelta(days=14)).isoformat()})
    name = 'students' if copy_id is not None else 'copies'
    result = query(name, filters, request.user)
    selected = dict(filters)
    if copy_id is not None:
        selected['copy_id'] = copy_id
    items = []
    for item in result['items']:
        ids = {'copy_id': copy_id, 'student_id': item['student_id']} if copy_id is not None else {'copy_id': item['copy_id']}
        items.append({'record': item, 'url': '?' + urlencode(ids),
            'condition_label': COPY_LABELS[item['condition']] if name == 'copies' else None,
            'reason_labels': [COPY_LABELS[reason] for reason in item['unavailable_reasons']] if name == 'copies' else []})
    return render(request, 'loans/select.html', {'listing': result, 'items': items,
        'select_students': copy_id is not None, 'copy_id': copy_id, 'filters': filters,
        'display_time': display_time(result),
        'next_url': '?' + urlencode(dict(selected, page=result['page']+1)) if result['page']*result['page_size'] < result['total'] else None,
        'previous_url': '?' + urlencode(dict(selected, page=result['page']-1)) if result['page'] > 1 else None})


def post_loans(request):
    build_operator_context(request, request_id=request.POST.get('request_id'), expected_versions={})
    allowed = {'csrfmiddlewaretoken','copy_id','student_id','operator_id','request_id','expected_versions'}
    if set(request.POST) - allowed or any(len(request.POST.getlist(key)) != 1 for key in request.POST):
        raise invalid('字段未知或重复。')
    form = BorrowForm(request.POST)
    if not form.is_valid():
        return failure(request, invalid('请检查提交资料。'), form)
    context = build_operator_context(request, request_id=form.cleaned_data['request_id'],
                                     expected_versions=form.cleaned_data['expected_versions'])
    result = execute('BORROW', {field: form.cleaned_data[field] for field in ('copy_id','student_id')}, context)
    response = HttpResponse(status=303)
    response['Location'] = reverse('request-receipt', args=[result['request_id']])
    return response


@never_cache
@login_required
@require_http_methods(['GET'])
def records(request):
    try:
        filters = request.GET.dict()
        if any(len(request.GET.getlist(key)) != 1 for key in request.GET):
            raise invalid('参数不可重复。')
        for field in ('copy_id', 'student_id'):
            if field in filters:
                filters[field] = html_id(filters[field])
        result = query('loans', filters, request.user)
        return render(request, 'loans/records.html', {'listing': result, 'statuses': [('ACTIVE','在借'),('RETURNED','已归还'),('LOST','遗失'),('VOIDED','已撤销')], 'display_time': display_time(result), 'filters': request.GET.dict(),
            'next_url': '?' + urlencode(dict(request.GET.dict(), page=result['page']+1)) if result['page']*result['page_size'] < result['total'] else None,
            'previous_url': '?' + urlencode(dict(request.GET.dict(), page=result['page']-1)) if result['page'] > 1 else None})
    except DomainError as error:
        return failure(request, error)


@never_cache
@login_required
@require_http_methods(['GET', 'POST'])
def renew(request, loan_id):
    from .forms import RenewForm
    try:
        identifier = html_id(loan_id)
        if request.method == 'GET':
            if request.GET:
                raise invalid('确认页不接受额外参数。')
            result = query('renew_form', {'loan_id': identifier}, request.user)
            form = RenewForm(initial={'loan_id': identifier, 'expected_versions': dumps(result['versions'])})
            return render(request, 'loans/renew.html', {'snapshot': result, 'form': form, 'display_time': display_time(result)})
        build_operator_context(request, request_id=request.POST.get('request_id'), expected_versions={})
        allowed = {'csrfmiddlewaretoken', 'loan_id', 'operator_id', 'request_id', 'expected_versions'}
        if set(request.POST) - allowed or any(len(request.POST.getlist(key)) != 1 for key in request.POST):
            raise invalid('字段未知或重复。')
        form = RenewForm(request.POST)
        if not form.is_valid():
            return failure(request, invalid('请检查提交资料。'), form)
        if form.cleaned_data['loan_id'] != identifier:
            raise invalid('借阅编号与地址不一致。')
        context = build_operator_context(request, request_id=form.cleaned_data['request_id'], expected_versions=form.cleaned_data['expected_versions'])
        result = execute('RENEW', {'loan_id': identifier}, context)
        response = HttpResponse(status=303)
        response['Location'] = reverse('request-receipt', args=[result['request_id']])
        return response
    except (AuthenticationRequired, OperatorRequired) as error:
        return failure(request, DomainError(error.code, error.message, field_errors=error.field_errors))
    except DomainError as error:
        return failure(request, error)
