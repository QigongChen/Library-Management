from django.urls import path
from . import views
urlpatterns = [path('history', views.records, name='history'), path('history/query', views.api, name='history-query')]
