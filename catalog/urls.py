from django.urls import path
from . import views

urlpatterns = [path('copies', views.copies, name='copies'),
               path('requests/<str:request_id>', views.receipt, name='request-receipt')]
