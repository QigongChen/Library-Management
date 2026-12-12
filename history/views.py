import sqlite3
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.db import DatabaseError, OperationalError
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_GET

from accounts.guards import AuthenticationRequired, require_authenticated_account
from accounts.operator_context import OperatorRequired, build_operator_context
from library_core.commands import execute
from library_core.errors import DomainError, invalid
from library_core.queries import query
from library_core.serialization import dumps
from loans.views import failure, receipt_redirect
from .forms import UndoForm


KIND_LABELS = {'BORROW':'借出', 'RENEW':'续借', 'RETURN':'归还', 'MARK_LOST':'登记遗失',
               'UNDO':'撤销', 'REGISTER_COPY':'图书建档', 'REGISTER_STUDENT':'学生建档',
               'REPAIR':'修复'}
CONDITION_LABELS = {'GOOD':'完好', 'DAMAGED':'破损', 'LOST':'遗失'}


def result(request):
    try:
        require_authenticated_account(request.user)
    except AuthenticationRequired as error:
        raise DomainError(error.code, error.message, status=401) from None
    if any(len(request.GET.getlist(key)) != 1 for key in request.GET):
        raise invalid('参数不可重复。')
    return query('history', request.GET.dict(), request.user)


@never_cache
@require_GET
def api(request):
    try:
        return JsonResponse(result(request))
    except DomainError as error:
        return JsonResponse(error.as_dict(), status=error.status)


@never_cache
@login_required
@require_GET
def records(request):
    try:
        listing = result(request)
    except DomainError as error:
        if error.code == 'AUTH_REQUIRED':
            return redirect_to_login(request.get_full_path())
        return render(request, 'history/records.html', {'error': error, 'filters': request.GET.dict()}, status=error.status)
    for item in listing['items']:
        item['kind_label'] = KIND_LABELS.get(item['kind'], item['kind'])
        item['end_label'] = {'RETURNED':'归还', 'LOST':'遗失'}.get(item['end_method'], '—')
        item['condition_label'] = CONDITION_LABELS.get(item['return_condition'], '—')
    filters = request.GET.dict()
    return render(request, 'history/records.html', {'listing': listing, 'filters': filters,
        'next_url': '?' + urlencode(dict(filters, page=listing['page']+1)) if listing['page']*listing['page_size'] < listing['total'] else None,
        'previous_url': '?' + urlencode(dict(filters, page=listing['page']-1)) if listing['page'] > 1 else None})


def undo_preview_result(request, operation_id):
    """Read-only preview payload; every failure stays a public DomainError."""
    try:
        require_authenticated_account(request.user)
    except AuthenticationRequired as error:
        raise DomainError(error.code, error.message, status=401) from None
    if request.GET:
        raise invalid('撤销预览不接受额外或重复参数。')
    return query('undo_preview', {'operation_id': operation_id}, request.user)


def resource_label(key, resources):
    info = resources.get(key) or {}
    identifier = key.split(':', 1)[1]
    if key.startswith('COPY:'):
        if not info:
            return f'实体册 #{identifier}'
        condition = CONDITION_LABELS.get(info.get('condition'), info.get('condition'))
        label = f'实体册 {info.get("copy_code")} {info.get("title")}（{condition}）'
    elif not info:
        return f'学生 #{identifier}'
    else:
        label = f'学生 {info.get("class_name")} {info.get("student_no")} {info.get("name")}'
    # Archived rows stay visible here, but must never read like a live record.
    return label if info.get('is_effective') is not False else label + '（已失效）'


def preview_context(snapshot):
    resources = snapshot['resources']
    blocking = []
    for item in snapshot['blocking_operations']:
        blocking.append(dict(item, kind_label=KIND_LABELS.get(item['kind'], item['kind']),
            shared_labels=[resource_label(key, resources) for key in item['shared_resources']]))
    context = {'snapshot': snapshot,
               'kind_label': KIND_LABELS.get(snapshot['kind'], snapshot['kind']),
               'blocking': blocking,
               'copy_label': resource_label(f"COPY:{snapshot['copy_id']}", resources) if snapshot['copy_id'] is not None else '—',
               'student_label': resource_label(f"STUDENT:{snapshot['student_id']}", resources) if snapshot['student_id'] is not None else '—',
               'versions': sorted(snapshot['versions'].items())}
    if snapshot['undo_record']:
        context['undo_record'] = snapshot['undo_record']
    return context


@never_cache
@require_GET
def undo_preview_api(request, operation_id):
    try:
        return JsonResponse(undo_preview_result(request, operation_id))
    except DomainError as error:
        return JsonResponse(error.as_dict(), status=error.status)


@never_cache
@login_required
@require_GET
def undo_preview_page(request, operation_id):
    try:
        snapshot = undo_preview_result(request, operation_id)
    except DomainError as error:
        if error.code == 'AUTH_REQUIRED':
            return redirect_to_login(request.get_full_path())
        return render(request, 'history/undo_preview.html', {'error': error}, status=error.status)
    return render(request, 'history/undo_preview.html', preview_context(snapshot))


UNDO_FIELDS = {'csrfmiddlewaretoken', *UndoForm.base_fields}

# What the submission will actually change, per target kind. Deliberately static:
# the confirmed facts live in the target's immutable snapshot, and a promise with
# concrete dates here would be a second, unchecked reading of the same data.
RESTORE_NOTES = {
    'BORROW': '恢复后：该借阅变为「已撤销」，释放一个在借名额；借阅记录与快照保留。',
    'RENEW': '恢复后：到期日与续借次数回到续借前的值，能否再续借按办理当日重新判断。',
    'RETURN': '恢复后：该借阅回到「在借」并重新占用名额；若原到期日已过，将立刻计入逾期并阻断新借。',
    'MARK_LOST': '恢复后：该借阅回到「在借」并重新占用名额，实体册回到登记遗失前的册况；原遗失记录仍可查。',
    'REPAIR': '恢复后：该实体册回到「破损」并停止借出；原修复记录仍可查。',
    'REGISTER_COPY': '恢复后：该实体册回到「已失效」，书名与作者回到建档前的值（首次建档只置为失效）；册号、册况、原操作与经办人保留。',
    'REGISTER_STUDENT': '恢复后：该学生资料回到「已失效」，姓名回到建档前的值（首次建档只置为失效）；班级与学号保留，原操作与经办人仍可查。',
}


@never_cache
@login_required
@require_http_methods(['GET', 'POST'])
def undo_operation(request, operation_id):
    """GET renders the reason form from a fresh preview; POST owns the write."""
    try:
        if request.method == 'GET':
            # A GET failure belongs on the preview page, not on the write error
            # page: that one offers "retry this query" against the same URL.
            try:
                return get_undo(request, operation_id)
            except DomainError as error:
                if error.code == 'AUTH_REQUIRED':
                    return redirect_to_login(request.get_full_path())
                return render(request, 'history/undo_preview.html', {'error': error},
                              status=error.status)
        return post_undo(request, operation_id)
    except (AuthenticationRequired, OperatorRequired) as error:
        return undo_failure(request, DomainError(error.code, error.message, status=400,
                                                 field_errors=error.field_errors))
    except DomainError as error:
        return undo_failure(request, error)
    except DatabaseError as error:
        code = getattr(error.__cause__, 'sqlite_errorcode', None)
        busy = isinstance(error, OperationalError) and code is not None and code & 0xff in (
            sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
        return undo_failure(request, DomainError('BUSY' if busy else 'INTERNAL_ERROR',
            '暂未完成，请保留原请求号重试。', status=503 if busy else 500, retryable=busy))


def get_undo(request, operation_id):
    if request.GET:
        raise invalid('撤销确认页不接受额外参数。')
    snapshot = query('undo_preview', {'operation_id': operation_id}, request.user)
    form = UndoForm(initial={'target_operation_id': operation_id,
                             'expected_versions': dumps(snapshot['versions'])})
    return render(request, 'history/undo_confirm.html',
                  dict(preview_context(snapshot), form=form,
                       restore_note=RESTORE_NOTES.get(snapshot['kind'])))


def post_undo(request, operation_id):
    # Identity precedes every field check, and the preview is never a licence.
    build_operator_context(request, request_id=request.POST.get('request_id'),
                           expected_versions={})
    if (request.FILES or set(request.POST) - UNDO_FIELDS
            or any(len(request.POST.getlist(key)) != 1 for key in request.POST)):
        raise invalid('字段未知或重复。')
    form = UndoForm(request.POST)
    if not form.is_valid():
        # The candidate may have been deactivated after the initial identity check.
        if 'operator_id' in form.errors:
            raise OperatorRequired()
        return undo_failure(request, invalid('请检查提交资料。'), form)
    if form.cleaned_data['target_operation_id'] != operation_id:
        raise invalid('目标操作编号与地址不一致。', field='target_operation_id')
    context = build_operator_context(request, request_id=form.cleaned_data['request_id'],
                                     expected_versions=form.cleaned_data['expected_versions'])
    try:
        result = execute('UNDO', {'target_operation_id': operation_id,
                                  'reason': form.cleaned_data['reason']}, context)
    except DomainError as error:
        if error.code == 'INVALID_INPUT' and error.field_errors:
            for field, messages in error.field_errors.items():
                if field in form.fields:
                    form.add_error(field, messages)
            return undo_failure(request, error, form)
        raise
    return receipt_redirect(result)


def undo_failure(request, error, form=None):
    """Reuse the shared failure page: it keeps the request id and the input.

    A stale version or a new dependency cannot be fixed by resending the same
    hidden versions, so those two offer the preview page that rebuilds them.
    """
    extra = {}
    if request.method == 'POST' and error.code in ('STALE_VERSION', 'DEPENDENCY_EXISTS'):
        extra['refresh_url'] = reverse('history-undo-preview',
                                      args=[request.resolver_match.kwargs['operation_id']])
    return failure(request, error, form, editable={'reason'}, extra=extra)
