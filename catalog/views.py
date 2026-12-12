from urllib.parse import urlencode
from datetime import datetime
import sqlite3

from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponse, JsonResponse
from django.db import DatabaseError, OperationalError
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from accounts.clock import beijing_time
from accounts.guards import AuthenticationRequired, require_authenticated_account
from accounts.operator_context import OperatorRequired, build_operator_context
from library_core.commands import execute
from library_core.errors import DomainError, invalid
from library_core.queries import query
from library_core.serialization import dumps, request_uuid
from students.forms import StudentForm
from .forms import CopyForm


def _filters(querydict):
    if any(len(querydict.getlist(key)) != 1 for key in querydict):
        raise invalid('筛选字段不可重复。')
    return querydict.dict()


def _failure(request, form, error):
    if error.code == 'AUTH_REQUIRED':
        return redirect_to_login(request.get_full_path())
    if error.code in ('BUSY', 'INTERNAL_ERROR'):
        return _retry_response(request, error)
    for field, messages in error.field_errors.items():
        form.add_error(field if field in form.fields else None, messages)
    return render(request, 'catalog/copies.html', {'form': form, 'error': error,
                  'acknowledgement': request.POST.get('same_entity_ack')}, status=error.status)


def _retry_response(request, error):
    fields = [(key, value) for key in ('request_id', 'expected_versions', 'operator_id',
              'copy_code', 'title', 'author', 'same_entity_ack') for value in request.POST.getlist(key)]
    return render(request, 'catalog/retry.html', {'error': error, 'submitted_fields': fields}, status=error.status)


@never_cache
@login_required
@require_http_methods(['GET', 'POST'])
def copies(request):
    if request.method == 'GET':
        try:
            filters = _filters(request.GET)
            result = query('copies', filters, request.user)
        except DomainError as error:
            if error.code == 'AUTH_REQUIRED':
                return redirect_to_login(request.get_full_path())
            return render(request, 'catalog/error.html', {'error': error}, status=error.status)
        next_filters = dict(filters, page=result['page'] + 1)
        previous_filters = dict(filters, page=result['page'] - 1)
        return render(request, 'catalog/copies.html', {'form': CopyForm(), 'listing': result,
            'filters': filters, 'display_time': beijing_time(datetime.fromisoformat(result['as_of'])).strftime('%Y-%m-%d %H:%M:%S'),
            'next_url': '?' + urlencode(next_filters) if result['page'] * result['page_size'] < result['total'] else None,
            'previous_url': '?' + urlencode(previous_filters) if result['page'] > 1 else None})
    try:
        return _post_copies(request)
    except DatabaseError as error:
        cause_code = getattr(error.__cause__, 'sqlite_errorcode', None)
        busy = (isinstance(error, OperationalError) and cause_code is not None
                and cause_code & 0xff in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED))
        failure = DomainError('BUSY' if busy else 'INTERNAL_ERROR',
            '暂未完成登记，请保留原请求号重试。', status=503 if busy else 500, retryable=busy)
        return _retry_response(request, failure)


def _post_copies(request):
    form = CopyForm(request.POST)
    # Identity precedes field validation; preserve exactly the submitted UUID.
    try:
        context = build_operator_context(request, request_id=request.POST.get('request_id'), expected_versions={})
    except (AuthenticationRequired, OperatorRequired) as error:
        form.is_valid()
        domain = DomainError(error.code, error.message, status=400, field_errors=error.field_errors)
        return _failure(request, form, domain)
    allowed = {'csrfmiddlewaretoken', 'operator_id', 'copy_code', 'title', 'author', 'request_id',
               'expected_versions', 'same_entity_ack'}
    if set(request.POST) - allowed or any(len(request.POST.getlist(key)) != 1 for key in request.POST):
        form.is_valid()
        return _failure(request, form, invalid('登记字段未知或重复。'))
    # The declaration is HTML-only: absent means "not a re-registration".
    acknowledgement = request.POST.get('same_entity_ack')
    if acknowledgement not in (None, 'true'):
        form.is_valid()
        return _failure(request, form, invalid('同一对象声明取值无效。', field='same_entity_ack'))
    if not form.is_valid():
        # Keep the declaration on the field-error page: without it the corrected
        # resubmit would look like a first registration and be rejected.
        return render(request, 'catalog/copies.html',
                      {'form': form, 'acknowledgement': acknowledgement}, status=400)
    try:
        context = build_operator_context(request, request_id=form.cleaned_data['request_id'],
                                         expected_versions=form.cleaned_data['expected_versions'])
        payload = {field: form.cleaned_data[field] for field in ('copy_code', 'title', 'author')}
        if acknowledgement == 'true':
            payload['same_entity_ack'] = True
        result = execute('REGISTER_COPY', payload, context)
    except (AuthenticationRequired, OperatorRequired) as error:
        return _failure(request, form, DomainError(error.code, error.message, field_errors=error.field_errors))
    except DomainError as error:
        return _failure(request, form, error)
    response = HttpResponse(status=303)
    response['Location'] = reverse('request-receipt', args=[result['request_id']])
    return response


def registration_preview_result(request):
    """Protected read of one archived registration, shared by the page and the API."""
    try:
        require_authenticated_account(request.user)
    except AuthenticationRequired as error:
        raise DomainError(error.code, error.message, status=401) from None
    return query('registration_preview', _filters(request.GET), request.user)


@never_cache
@require_GET
def registration_preview_api(request):
    try:
        return JsonResponse(registration_preview_result(request))
    except DomainError as error:
        return JsonResponse(error.as_dict(), status=error.status)


@never_cache
@login_required
@require_GET
def registrations(request):
    """The only correction entry point: look the archived row up, then re-register it.

    Without filters the page only shows the lookup forms, so the navigation link
    never lands on a validation error.
    """
    if not request.GET:
        return render(request, 'catalog/registrations.html', {'filters': {}})
    try:
        snapshot = registration_preview_result(request)
    except DomainError as error:
        if error.code == 'AUTH_REQUIRED':
            return redirect_to_login(request.get_full_path())
        return render(request, 'catalog/registrations.html',
                      {'error': error, 'filters': request.GET.dict()}, status=error.status)
    context = {'snapshot': snapshot, 'filters': request.GET.dict()}
    if snapshot['can_reregister']:
        context.update(**_reregistration_form(snapshot))
    return render(request, 'catalog/registrations.html', context)


def _reregistration_form(snapshot):
    """Pre-fill the ordinary registration form with the archived row and its version."""
    record, versions = snapshot['existing_record'], dumps(snapshot['versions'])
    if snapshot['resource_type'] == 'COPY':
        form = CopyForm(initial={'copy_code': record['copy_code'], 'title': record['title'],
                                 'author': record['author'], 'expected_versions': versions})
        return {'form': form, 'form_action': reverse('copies')}
    form = StudentForm(initial={'class_name': record['class_name'], 'student_no': record['student_no'],
                                'name': record['name'], 'expected_versions': versions})
    return {'form': form, 'form_action': reverse('students')}


@never_cache
@login_required
@require_GET
def receipt(request, request_id):
    try:
        attempted_id = request_uuid(request_id)
    except DomainError:
        attempted_id = None
    try:
        if request.GET:
            raise invalid('收据页面不接受额外筛选字段。')
        result = query('request_receipt', {'request_id': request_id}, request.user)
    except DomainError as error:
        if error.code == 'AUTH_REQUIRED':
            return redirect_to_login(request.get_full_path())
        return render(request, 'catalog/error.html', {'error': error, 'attempted_id': attempted_id}, status=error.status)
    return render(request, 'catalog/receipt.html', {'receipt': result})
