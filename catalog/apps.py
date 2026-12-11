from django.apps import AppConfig


class CatalogConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'catalog'

    def ready(self):
        from library_core.commands import COMMAND_POLICIES
        from library_core.queries import QUERY_POLICIES
        from .commands import RegisterCopy
        from .queries import copies
        COMMAND_POLICIES['REGISTER_COPY'] = RegisterCopy()
        QUERY_POLICIES['copies'] = copies
