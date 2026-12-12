from django.apps import AppConfig


class LoansConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'loans'

    def ready(self):
        from library_core.commands import COMMAND_POLICIES
        from library_core.queries import QUERY_POLICIES
        from .commands import Borrow, Renew, Repair, Return, MarkLost
        from .queries import borrow_form, loans, renew_form, repair_form, return_form, mark_lost_form
        COMMAND_POLICIES['BORROW'] = Borrow()
        COMMAND_POLICIES['RENEW'] = Renew()
        COMMAND_POLICIES['RETURN'] = Return()
        COMMAND_POLICIES['REPAIR'] = Repair()
        COMMAND_POLICIES['MARK_LOST'] = MarkLost()
        QUERY_POLICIES['mark_lost_form'] = mark_lost_form
        QUERY_POLICIES['renew_form'] = renew_form
        QUERY_POLICIES['return_form'] = return_form
        QUERY_POLICIES['repair_form'] = repair_form
        QUERY_POLICIES['loans'] = loans
        QUERY_POLICIES['borrow_form'] = borrow_form
