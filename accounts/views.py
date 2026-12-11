from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from .guards import require_authenticated_account


class SharedAuthenticationForm(AuthenticationForm):
    error_messages = {
        'invalid_login': '账号或密码不正确，请重试。',
        'inactive': '账号或密码不正确，请重试。',
    }


class SharedLoginView(LoginView):
    template_name = 'accounts/login.html'
    authentication_form = SharedAuthenticationForm
    # Django validates next against the request host, rejecting external URLs.


class SharedLogoutView(LogoutView):
    http_method_names = ['post', 'options']

    def get_success_url(self):
        return '/login'


@never_cache
@login_required
@require_GET
def home(request):
    require_authenticated_account(request.user)
    return render(request, 'accounts/home.html')
