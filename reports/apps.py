from django.apps import AppConfig


class ReportsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'reports'

    def ready(self):
        from library_core.queries import QUERY_POLICIES
        from .queries import overdue
        QUERY_POLICIES['overdue'] = overdue
