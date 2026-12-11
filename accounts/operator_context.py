"""Shared request boundary and immutable identity snapshot for future execute services.

No business command or audit persistence is implemented in this story.
"""
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Mapping

from django.contrib.auth import get_user_model

from .clock import as_utc
from .guards import AuthenticationRequired, require_authenticated_account
from .models import Operator


class OperatorRequired(Exception):
    code = 'OPERATOR_REQUIRED'
    message = '请显式选择有效的实际管理员。'
    retryable = False

    def __init__(self):
        super().__init__(self.message)
        self.field_errors = {'operator_id': [self.message]}
        self.blocking_operation_ids = []


def require_active_operator(operator_id):
    if isinstance(operator_id, bool):
        raise OperatorRequired()
    if isinstance(operator_id, str):
        if not operator_id.isascii() or not operator_id.isdecimal():
            raise OperatorRequired()
        # Avoid oversized decimal conversions or database integer overflow.
        if len(operator_id) > 19:
            raise OperatorRequired()
        operator_id = int(operator_id)
    if not isinstance(operator_id, int) or not 0 < operator_id <= 9223372036854775807:
        raise OperatorRequired()
    try:
        return Operator.objects.using('default').get(pk=operator_id, active=True)
    except Operator.DoesNotExist:
        raise OperatorRequired() from None


@dataclass(frozen=True)
class OperatorContext:
    account: object
    operator_id: int
    request_id: object
    expected_versions: Mapping


def build_operator_context(request, *, request_id, expected_versions):
    """Use only request.user for authentication; take the explicit ID from this POST.

    request_id and expected_versions are parsed by the command's own input boundary.
    Versions are scalar integer values, copied to prevent later form mutation.
    """
    account = require_authenticated_account(request.user)
    values = request.POST.getlist('operator_id')
    if len(values) != 1:
        raise OperatorRequired()
    operator = require_active_operator(values[0])
    versions = dict(expected_versions)
    if any(not isinstance(value, int) or isinstance(value, bool) for value in versions.values()):
        raise ValueError('expected_versions 必须包含整数版本。')
    return OperatorContext(account, operator.pk, request_id, MappingProxyType(versions))


@dataclass(frozen=True)
class IdentitySnapshot:
    account_id: int
    operator_id: int
    operator_name: str
    operator_student_no: str
    occurred_at: datetime


def snapshot_identity(context, *, server_time):
    """Call inside execute's default write transaction after acquiring its lock.

    server_time must be execute's one server_now() result, never a request value.
    Recheck the candidate here, even if it was active at request parsing time.
    """
    account = require_authenticated_account(context.account)
    User = get_user_model()
    try:
        account = User.objects.using('default').get(pk=account.pk, is_active=True)
    except User.DoesNotExist:
        raise AuthenticationRequired() from None
    operator = require_active_operator(context.operator_id)
    return IdentitySnapshot(account.pk, operator.pk, operator.name,
                            operator.student_no, as_utc(server_time))
