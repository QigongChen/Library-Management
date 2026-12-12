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
    kinds = {'BORROW':'借出', 'RENEW':'续借', 'RETURN':'归还', 'MARK_LOST':'登记遗失', 'UNDO':'撤销', 'REGISTER_COPY':'图书建档', 'REGISTER_STUDENT':'学生建档', 'REPAIR':'修复'}
    for item in listing['items']:
        item['kind_label'] = kinds.get(item['kind'], item['kind'])
        item['end_label'] = {'RETURNED':'归还', 'LOST':'遗失'}.get(item['end_method'], '—')
        item['condition_label'] = {'GOOD':'完好', 'DAMAGED':'破损'}.get(item['return_condition'], '—')
    filters = request.GET.dict()
    return render(request, 'history/records.html', {'listing': listing, 'filters': filters,
        'next_url': '?' + urlencode(dict(filters, page=listing['page']+1)) if listing['page']*listing['page_size'] < listing['total'] else None,
        'previous_url': '?' + urlencode(dict(filters, page=listing['page']-1)) if listing['page'] > 1 else None})
