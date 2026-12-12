from django.urls import path
from . import views

urlpatterns = [path('copies', views.copies, name='copies'),
               path('registrations', views.registrations, name='registrations'),
               path('registrations/preview', views.registration_preview_api, name='registration-preview'),
               path('requests/<str:request_id>', views.receipt, name='request-receipt')]
