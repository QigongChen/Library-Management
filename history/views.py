from urllib.parse import urlencode
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from accounts.guards import AuthenticationRequired, require_authenticated_account
from library_core.errors import DomainError, invalid
from library_core.queries import query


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
        return f'实体册 {info.get("copy_code")} {info.get("title")}（{condition}）'
    if not info:
        return f'学生 #{identifier}'
    return f'学生 {info.get("class_name")} {info.get("student_no")} {info.get("name")}'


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
