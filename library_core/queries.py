"""Snapshot query boundary; policies return fully materialized JSON objects."""
from django.contrib.auth import get_user_model
import logging

from django.db import DatabaseError, transaction

from accounts.clock import beijing_time, server_now
from accounts.guards import AuthenticationRequired, require_authenticated_account
from .errors import DomainError, invalid
from .models import RequestReceipt
from .serialization import dumps, loads_object, request_uuid

QUERY_POLICIES = {}
logger = logging.getLogger(__name__)


def _receipt(filters, account, instant):
    if set(filters) != {'request_id'}:
        raise invalid('收据查询仅接受 request_id。')
    request_id = request_uuid(filters['request_id'])
    receipt = RequestReceipt.objects.using('read').filter(
        account_id=account.pk, request_id=request_id).first()
    if receipt is None:
        raise DomainError('NOT_FOUND', '未找到已提交的收据，请保留原请求号。', status=404)
    try:
        result = loads_object(receipt.result_json)
    except DomainError:
        raise ValueError('Invalid stored receipt') from None
    return {'as_of': instant.isoformat(), 'request_id': request_id, 'result': result}


def query(name, filters, authenticated_account):
    try:
        return _query(name, filters, authenticated_account)
    except DomainError:
        raise
    except DatabaseError:
        logger.exception('Query database failure')
        raise DomainError('INTERNAL_ERROR', '查询未完成，请重试。', status=500) from None
    except Exception:
        logger.exception('Query failure')
        raise DomainError('INTERNAL_ERROR', '查询未完成，请重试。', status=500) from None


def _query(name, filters, authenticated_account):
    try:
        account = require_authenticated_account(authenticated_account)
    except AuthenticationRequired as error:
        raise DomainError(error.code, error.message, status=401) from None
    if type(filters) is not dict:
        raise invalid('筛选条件必须为对象。')
    filters = loads_object(dumps(filters))
    if type(name) is not str or (name != 'request_receipt' and name not in QUERY_POLICIES):
        raise invalid('未知查询。')
    instant = server_now()
    with transaction.atomic(using='read'):
        if not get_user_model().objects.using('read').filter(pk=account.pk, is_active=True).exists():
            raise DomainError('AUTH_REQUIRED', '请先登录。', status=401)
        if name == 'request_receipt':
            result = _receipt(filters, account, instant)
        else:
            result = QUERY_POLICIES[name](filters, account, instant, beijing_time(instant).date())
        # Encoding inside the transaction also rejects lazy values escaping it.
        try:
            return loads_object(dumps(result))
        except DomainError:
            raise ValueError('Invalid query output') from None
