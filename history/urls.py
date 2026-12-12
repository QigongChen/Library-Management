from django.urls import path
from . import views

urlpatterns = [
    path('history', views.records, name='history'),
    path('history/query', views.api, name='history-query'),
    path('history/<int:operation_id>/undo-preview', views.undo_preview_page, name='history-undo-preview'),
    path('history/<int:operation_id>/undo-preview/query', views.undo_preview_api, name='history-undo-preview-query'),
    path('operations/<int:operation_id>/undo', views.undo_operation, name='operation-undo'),
]
