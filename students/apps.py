from django.apps import AppConfig


class StudentsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'students'

    def ready(self):
        from library_core.commands import COMMAND_POLICIES
        from library_core.queries import QUERY_POLICIES
        from .policies import RegisterStudent, list_students

        COMMAND_POLICIES['REGISTER_STUDENT'] = RegisterStudent()
        QUERY_POLICIES['students'] = list_students
