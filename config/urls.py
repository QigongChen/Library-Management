from django.conf import settings
from django.http import FileResponse
from django.urls import include, path
from django.views.decorators.http import require_safe


@require_safe
def app_css(request):
    """Serve only the fixed local stylesheet, including when DEBUG=False."""
    return FileResponse((settings.BASE_DIR / 'static' / 'app.css').open('rb'),
                        content_type='text/css; charset=utf-8')


urlpatterns = [
    path('', include('accounts.urls')),
    path('', include('catalog.urls')),
    path('', include('students.urls')),
    path('', include('loans.urls')),
    path('', include('history.urls')),
    path('', include('reports.urls')),
    path('static/app.css', app_css, name='app-css'),
]
