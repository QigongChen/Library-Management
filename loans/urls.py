from django.urls import path
from .views import loans, records, renew

urlpatterns = [path('loans/records', records, name='loan-records'), path('loans/<str:loan_id>/renew', renew, name='loan-renew'), path('loans', loans, name='loans')]
