from django.urls import path
from .views import students

urlpatterns = [path('students', students, name='students'), path('students/register', students, name='student-register')]
