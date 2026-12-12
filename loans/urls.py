from django.urls import path
from .views import loans, records, renew, repair, return_loan, mark_lost

urlpatterns = [
    path('loans/records', records, name='loan-records'),
    path('loans/<str:loan_id>/renew', renew, name='loan-renew'),
    path('loans/<str:loan_id>/return', return_loan, name='loan-return'),
    path('loans/<str:loan_id>/lost', mark_lost, name='loan-lost'),
    path('copies/<str:copy_id>/repair', repair, name='copy-repair'),
    path('loans', loans, name='loans'),
]
