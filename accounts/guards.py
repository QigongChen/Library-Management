"""Reusable authentication boundary for future services."""
class AuthenticationRequired(Exception):
    code = 'AUTH_REQUIRED'
    message = '请先登录。'
    retryable = False

    def __init__(self):
        super().__init__(self.message)
        self.field_errors = {}
        self.blocking_operation_ids = []


def require_authenticated_account(authenticated_account):
    """Pass request.user resolved by server authentication, never a form account_id.

    Call before any business read/write in future execute/query services.
    """
    if (authenticated_account is None
            or not authenticated_account.is_authenticated
            or not authenticated_account.is_active):
        raise AuthenticationRequired()
    return authenticated_account
