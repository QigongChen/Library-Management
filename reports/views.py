from datetime import datetime
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from accounts.clock import beijing_time
from library_core.errors import DomainError, invalid
from library_core.queries import query


@never_cache
@login_required
@require_GET
def overdue_list(request):
    filters = request.GET.dict()
    try:
        if any(len(request.GET.getlist(field)) != 1 for field in request.GET):
            raise invalid('筛选字段不可重复。')
        listing = query('overdue', filters, request.user)
    except DomainError as error:
        if error.code == 'AUTH_REQUIRED':
            return redirect_to_login(request.get_full_path())
        return render(request, 'reports/overdue.html', {'error': error, 'filters': filters}, status=error.status)
    return render(request, 'reports/overdue.html', {
        'listing': listing, 'filters': filters,
        'display_time': beijing_time(datetime.fromisoformat(listing['as_of'])).strftime('%Y-%m-%d %H:%M:%S'),
        'first_url': '?' + urlencode(dict(filters, page=1)),
        'previous_url': '?' + urlencode(dict(filters, page=listing['page'] - 1)) if listing['page'] > 1 else None,
        'next_url': '?' + urlencode(dict(filters, page=listing['page'] + 1)) if listing['page'] * listing['page_size'] < listing['total'] else None,
    })
