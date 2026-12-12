from django.apps import AppConfig


class LoansConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'loans'

    def ready(self):
        from library_core.commands import COMMAND_POLICIES
        from library_core.queries import QUERY_POLICIES
        from .commands import Borrow
        from .queries import borrow_form
        COMMAND_POLICIES['BORROW'] = Borrow()
        QUERY_POLICIES['borrow_form'] = borrow_form
