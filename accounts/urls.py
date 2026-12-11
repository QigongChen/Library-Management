from django.urls import path
from .views import SharedLoginView, SharedLogoutView, home

urlpatterns = [
    path('', home, name='home'),
    path('login', SharedLoginView.as_view(), name='login'),
    path('logout', SharedLogoutView.as_view(), name='logout'),
]
