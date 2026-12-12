from django.apps import AppConfig


class CatalogConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'catalog'

    def ready(self):
        from library_core.commands import COMMAND_POLICIES
        from library_core.queries import QUERY_POLICIES
        from .commands import RegisterCopy
        from .queries import copies
        from .registrations import registration_preview
        COMMAND_POLICIES['REGISTER_COPY'] = RegisterCopy()
        QUERY_POLICIES['copies'] = copies
        QUERY_POLICIES['registration_preview'] = registration_preview
