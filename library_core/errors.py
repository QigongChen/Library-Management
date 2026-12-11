"""Public errors have exactly the five fields in TEAM-CONTRACT."""


class DomainError(Exception):
    def __init__(self, code, message, *, status=400, field_errors=None,
                 blocking_operation_ids=None, retryable=False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.field_errors = field_errors or {}
        self.blocking_operation_ids = blocking_operation_ids or []
        self.retryable = retryable

    def as_dict(self):
        return {key: getattr(self, key) for key in (
            'code', 'message', 'field_errors', 'blocking_operation_ids', 'retryable')}


def invalid(message='输入格式无效。', *, field=None):
    return DomainError('INVALID_INPUT', message,
                       field_errors={field: [message]} if field else {})
