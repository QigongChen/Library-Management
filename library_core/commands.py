"""One write boundary. Product apps supply policies; this module registers none.

Policy.validate(payload) checks basic fields without writing. Policy.apply runs
inside the default transaction, validates actual resources/expected versions and
domain rules, writes state/versions, and returns a Mutation. It must not commit,
open a transaction or return model/queryset values in its JSON snapshots.
"""
from dataclasses import dataclass, field
from collections.abc import Mapping
import hashlib
import logging
import sqlite3

from django.db import DatabaseError, OperationalError, connections, transaction

from accounts.clock import server_now
from accounts.guards import AuthenticationRequired, require_authenticated_account
from accounts.operator_context import OperatorRequired, require_active_operator, snapshot_identity
from .errors import DomainError, invalid
from .models import Operation, OperationResource, RequestReceipt
from .serialization import MAX_ID, dumps, loads_object, request_uuid, versions_object

logger = logging.getLogger(__name__)
# Populated explicitly by product apps at startup, or patched by tests.
COMMAND_POLICIES = {}


@dataclass(frozen=True)
class Mutation:
    before_fields: dict = field(default_factory=dict)
    after_fields: dict = field(default_factory=dict)
    resources: tuple = ()  # (resource_type, positive_id); policy verifies existence
    affected_ids: dict = field(default_factory=lambda: {
        'copy_ids': [], 'student_ids': [], 'loan_ids': []})
    versions: dict = field(default_factory=dict)
    message: str = '操作成功。'
    # Optional callable(operation, identity) run after this operation and its
    # resource rows exist and before the receipt: the only place a policy can
    # append a row that must reference the operation execute just created
    # (UndoRecord.undo_operation) inside the same IMMEDIATE transaction.
    after_create: object = None


def _validate_mutation(mutation):
    # These are programmer contract failures, hence INTERNAL_ERROR + rollback.
    if not isinstance(mutation, Mutation):
        raise TypeError('Policy must return Mutation')
    if type(mutation.before_fields) is not dict or type(mutation.after_fields) is not dict:
        raise TypeError('Snapshots must be objects')
    if (type(mutation.affected_ids) is not dict or set(mutation.affected_ids) != {
            'copy_ids', 'student_ids', 'loan_ids'} or type(mutation.message) is not str):
        raise TypeError('Invalid result shape')
    for identifiers in mutation.affected_ids.values():
        if type(identifiers) is not list or any(
                type(identifier) is not int or not 0 < identifier <= MAX_ID for identifier in identifiers):
            raise TypeError('Invalid affected IDs')
    for resource_type, identifier in mutation.resources:
        if resource_type not in ('COPY', 'STUDENT') or type(identifier) is not int or not 0 < identifier <= MAX_ID:
            raise TypeError('Invalid resource relation')
    try:
        versions_object(mutation.versions)
    except DomainError:
        raise TypeError('Invalid mutation versions') from None
    if mutation.after_create is not None and not callable(mutation.after_create):
        raise TypeError('Invalid after_create hook')


def _is_busy(error):
    cause = error.__cause__
    code = getattr(cause, 'sqlite_errorcode', None)
    return code is not None and code & 0xff in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)


def _output_json(value):
    try:
        return dumps(value)
    except DomainError:
        raise ValueError('Invalid server output') from None


def _stored_object(value):
    try:
        return loads_object(value)
    except DomainError:
        raise ValueError('Invalid stored receipt') from None


def execute(command_name, payload, context):
    try:
        return _execute(command_name, payload, context)
    except (AuthenticationRequired, OperatorRequired) as error:
        raise DomainError(error.code, error.message, status=401 if error.code == 'AUTH_REQUIRED' else 400,
                          field_errors=error.field_errors) from None
    except DomainError:
        raise
    except DatabaseError as error:
        if isinstance(error, OperationalError) and _is_busy(error):
            raise DomainError('BUSY', '数据库忙，请沿用原请求号重试。', status=503,
                              retryable=True) from None
        logger.exception('Command database failure')
        raise DomainError('INTERNAL_ERROR', '操作未完成，请沿用原请求号重试。', status=500) from None
    except Exception:
        logger.exception('Command failure')
        raise DomainError('INTERNAL_ERROR', '操作未完成，请沿用原请求号重试。', status=500) from None


def _execute(command_name, payload, context):
    require_authenticated_account(context.account)
    require_active_operator(context.operator_id)
    request_id = request_uuid(context.request_id)
    if not isinstance(context.expected_versions, Mapping):
        raise invalid('版本必须为对象。', field='expected_versions')
    versions = versions_object(context.expected_versions)
    if type(command_name) is not str or command_name not in COMMAND_POLICIES:
        raise invalid('未知命令。')
    if type(payload) is not dict:
        raise invalid('输入必须为对象。')
    # Own a deep copy: policy normalization cannot alter the request digest/input.
    original = loads_object(dumps(payload))
    policy = COMMAND_POLICIES[command_name]
    digest = hashlib.sha256(dumps({'command_name': command_name, 'payload': original,
        'operator_id': int(context.operator_id), 'expected_versions': versions}).encode('utf-8')).hexdigest()
    connection = connections['default']
    if connection.in_atomic_block or connection.settings_dict['OPTIONS'].get('transaction_mode') != 'IMMEDIATE':
        raise RuntimeError('execute must own its outermost IMMEDIATE transaction')
    with transaction.atomic(using='default', durable=True):
        instant = server_now()
        identity = snapshot_identity(context, server_time=instant)
        receipt = RequestReceipt.objects.using('default').filter(
            account_id=identity.account_id, request_id=request_id).first()
        if receipt is not None:
            if receipt.payload_hash != digest:
                raise DomainError('IDEMPOTENCY_CONFLICT', '请求号已用于不同内容。', status=409)
            return _stored_object(receipt.result_json)
        # Successful historical requests retain their receipts even when new
        # registrations adopt stricter input rules. Validate only new work.
        prepared = policy.validate(loads_object(dumps(original)))
        mutation = policy.apply(prepared, versions, identity)
        _validate_mutation(mutation)
        operation = Operation.objects.using('default').create(
            kind=command_name, account_id=identity.account_id, operator_id=identity.operator_id,
            operator_name=identity.operator_name, operator_student_no=identity.operator_student_no,
            occurred_at=identity.occurred_at, input=dumps(original),
            before_fields=_output_json(mutation.before_fields), after_fields=_output_json(mutation.after_fields),
            schema_version=1)
        OperationResource.objects.using('default').bulk_create([
            OperationResource(operation=operation, resource_type=kind, resource_id=resource_id)
            for kind, resource_id in mutation.resources])
        if mutation.after_create is not None:
            mutation.after_create(operation, identity)
        result = {'operation_id': operation.pk, 'request_id': request_id,
                  'affected_ids': mutation.affected_ids, 'versions': versions_object(mutation.versions),
                  'message': mutation.message}
        encoded = _output_json(result)
        RequestReceipt.objects.using('default').create(account_id=identity.account_id,
            request_id=request_id, payload_hash=digest, operation=operation, result_json=encoded)
        return loads_object(encoded)
