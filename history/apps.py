from django.apps import AppConfig

class HistoryConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'history'

    def ready(self):
        from library_core.queries import QUERY_POLICIES
        from .queries import history
        from .undo import undo_preview
        QUERY_POLICIES['history'] = history
        QUERY_POLICIES['undo_preview'] = undo_preview
