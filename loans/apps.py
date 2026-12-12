from django.apps import AppConfig


class LoansConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'loans'

    def ready(self):
        from library_core.commands import COMMAND_POLICIES
        from library_core.queries import QUERY_POLICIES
        from .commands import Borrow, Renew
        from .queries import borrow_form, renew_form, loans
        COMMAND_POLICIES['BORROW'] = Borrow()
        COMMAND_POLICIES['RENEW'] = Renew()
        QUERY_POLICIES['renew_form'] = renew_form
        QUERY_POLICIES['loans'] = loans
        QUERY_POLICIES['borrow_form'] = borrow_form
