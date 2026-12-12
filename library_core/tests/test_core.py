"""Candidate-neutral policies over auth.Group, never product registration code.

COPY resource IDs here are synthetic policy outputs solely to exercise the
structured audit relation. No real copy/student existence integration is claimed.
"""
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import threading
import time
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser, Group
from django.db import IntegrityError, connections, router
from django.db.models.deletion import ProtectedError
from django.test import SimpleTestCase, TransactionTestCase

from accounts.models import Operator
from accounts.operator_context import OperatorContext
from library_core import commands, queries
from library_core.commands import Mutation, execute
from library_core.errors import DomainError, invalid
from library_core.models import Operation, OperationResource, RequestReceipt
from library_core.queries import query
from library_core.serialization import dumps, loads_object, request_uuid, versions_object


class MarkerPolicy:
    """Only tests inject this policy; the product registry stays empty."""
    def __init__(self, after_create=None):
        self.after_create = after_create

    def validate(self, payload):
        if set(payload) != {'marker'} or type(payload['marker']) is not str or not payload['marker'].strip():
            raise invalid('测试标记无效。', field='marker')
        return payload['marker'].strip()

    def apply(self, marker, versions, identity):
        if versions:
            raise DomainError('STALE_VERSION', '测试版本不匹配。', status=409)
        if Group.objects.using('default').filter(name=marker).exists():
            raise DomainError('INVALID_INPUT', '重复测试标记。', status=409,
                              field_errors={'marker': ['重复测试标记。']})
        marker = Group.objects.using('default').create(name=marker)
        return Mutation(after_fields={f'COPY:{marker.pk}': {'marker': marker.name}},
                        resources=(('COPY', marker.pk),),
                        affected_ids={'copy_ids': [marker.pk], 'student_ids': [], 'loan_ids': []},
                        versions={f'COPY:{marker.pk}': 1},
                        after_create=self.after_create)


class SerializationTests(SimpleTestCase):
    def test_canonical_json_preserves_content_and_rejects_non_json(self):
        self.assertEqual(dumps({'z': ' 007 ', 'a': '中文'}), '{"a":"中文","z":" 007 "}')
        for value in [{'x': float('nan')}, {'x': float('inf')}, {'x': '\ud800'},
                      {1: 'bad'}, {'x': (1, 2)}, {'x': object()}]:
            with self.subTest(value=repr(value)), self.assertRaises(DomainError):
                dumps(value)

    def test_json_objects_reject_duplicates_constants_arrays_and_surrogates(self):
        for text in ['{"a":1,"a":2}', '{"x":NaN}', '[]', 'null', '{"x":"\\ud800"}',
                     '{"x":1e999}', 'bad']:
            with self.subTest(text=text), self.assertRaises(DomainError):
                loads_object(text)

    def test_uuid_and_version_shapes(self):
        request = str(uuid4())
        self.assertEqual(request_uuid(request), request)
        for value in [request.replace('-', ''), request.upper(), None, uuid4()]:
            with self.subTest(value=value), self.assertRaises(DomainError):
                request_uuid(value)
        good = {'COPY:1': 2, 'STUDENT:2': 1, 'LOAN:3': 4}
        self.assertEqual(versions_object(dumps(good)), good)
        for value in [[], {'COPY:01': 1}, {'COPY:1': True}, {'COPY:0': 1}, {'OTHER:1': 1},
                      {'COPY:1': 0}, {'COPY:' + '9' * 5000: 1}, {'COPY:1': 2**64}]:
            with self.subTest(value=repr(value)), self.assertRaises(DomainError):
                versions_object(value)


class CoreTests(TransactionTestCase):
    databases = {'default', 'read'}

    def setUp(self):
        self.account = get_user_model().objects.create_user('neutral-test')
        self.operator = Operator.objects.create(name='模拟管理员', student_no='007')
        self.context = OperatorContext(self.account, self.operator.pk, str(uuid4()), {})
        self.registry = patch.dict(commands.COMMAND_POLICIES, {'REPAIR': MarkerPolicy()}, clear=True)
        self.registry.start()
        self.addCleanup(self.registry.stop)

    def counts(self):
        return tuple(model.objects.count() for model in (Group, Operation, OperationResource, RequestReceipt))

    def test_no_product_policy_is_registered_on_import(self):
        with patch.dict(commands.COMMAND_POLICIES, {}, clear=True):
            with self.assertRaises(DomainError) as error:
                execute('REGISTER_COPY', {}, self.context)
            self.assertEqual(error.exception.code, 'INVALID_INPUT')
            self.assertEqual(self.counts(), (0, 0, 0, 0))

    def test_audit_is_append_only_and_identity_references_are_protected(self):
        execute('REPAIR', {'marker': 'immutable'}, self.context)
        for model in (Operation, OperationResource, RequestReceipt):
            instance = model.objects.get()
            with self.assertRaises(TypeError):
                instance.save()
            with self.assertRaises(TypeError):
                instance.delete()
            with self.assertRaises(TypeError):
                model.objects.all().delete()
            with self.assertRaises(TypeError):
                model.objects.filter(pk=instance.pk).update(pk=instance.pk)
        for identity in (self.operator, self.account):
            with self.assertRaises(ProtectedError):
                identity.delete()
        operation = Operation.objects.get()
        values = {field.attname: getattr(operation, field.attname) for field in Operation._meta.fields}
        with self.assertRaises(IntegrityError):
            Operation(**values).save()
        with self.assertRaises(TypeError):
            Operation.objects.bulk_create([], update_conflicts=True)

    def test_structured_database_constraints(self):
        execute('REPAIR', {'marker': 'constraints'}, self.context)
        operation = Operation.objects.get()
        resource = OperationResource.objects.get()
        for values in [dict(resource_type='COPY', resource_id=resource.resource_id),
                       dict(resource_type='COPY', resource_id=0),
                       dict(resource_type='LOAN', resource_id=1)]:
            with self.assertRaises(IntegrityError):
                OperationResource.objects.create(operation=operation, **values)
        receipt = RequestReceipt.objects.get()
        with self.assertRaises(IntegrityError):
            RequestReceipt.objects.create(account=self.account, request_id=receipt.request_id,
                payload_hash=receipt.payload_hash, operation=operation, result_json=receipt.result_json)

    def test_query_authentication_and_filter_boundary(self):
        with self.assertRaises(DomainError) as error:
            query('unknown', {}, AnonymousUser())
        self.assertEqual(error.exception.code, 'AUTH_REQUIRED')
        for name, filters in [('unknown', {}), ([], {}), ('request_receipt', {}),
                              ('request_receipt', {'request_id': self.context.request_id, 'unknown': ''})]:
            with self.assertRaises(DomainError) as error:
                query(name, filters, self.account)
            self.assertEqual(error.exception.code, 'INVALID_INPUT')

    def test_success_snapshots_and_receipt_exact_contract(self):
        instant = datetime(2026, 12, 10, 16, 1, tzinfo=timezone.utc)
        def locked_clock():
            self.assertTrue(connections['default'].in_atomic_block)
            contender = sqlite3.connect(connections['default'].settings_dict['NAME'], timeout=0)
            try:
                with self.assertRaises(sqlite3.OperationalError):
                    contender.execute('BEGIN IMMEDIATE')
            finally:
                contender.close()
            return instant
        with patch('library_core.commands.server_now', side_effect=locked_clock) as clock:
            result = execute('REPAIR', {'marker': ' 007 '}, self.context)
        clock.assert_called_once_with()
        self.assertEqual(set(result), {'operation_id', 'request_id', 'affected_ids', 'versions', 'message'})
        self.assertEqual(self.counts(), (1, 1, 1, 1))
        operation = Operation.objects.get()
        self.assertEqual(operation.input, '{"marker":" 007 "}')
        self.assertEqual(operation.before_fields, '{}')
        self.assertEqual(operation.occurred_at, instant)
        self.assertEqual((operation.account_id, operation.operator_id, operation.operator_name,
                          operation.operator_student_no, operation.schema_version),
                         (self.account.pk, self.operator.pk, '模拟管理员', '007', 1))
        receipt = query('request_receipt', {'request_id': self.context.request_id}, self.account)
        self.assertEqual(set(receipt), {'as_of', 'request_id', 'result'})
        self.assertEqual(receipt['result'], result)
        with self.assertNumQueries(0, using='read'):
            self.assertEqual(loads_object(dumps(receipt))['result'], result)
        Operator.objects.filter(pk=self.operator.pk).update(name='修改后')
        self.assertEqual(Operation.objects.get().operator_name, '模拟管理员')

    def test_after_create_is_optional_and_output_stays_byte_identical(self):
        self.assertIsNone(Mutation().after_create)
        result = execute('REPAIR', {'marker': 'plain'}, self.context)
        self.assertEqual(set(result), {'operation_id', 'request_id', 'affected_ids', 'versions', 'message'})
        resource = result['affected_ids']['copy_ids'][0]
        self.assertEqual(RequestReceipt.objects.get().result_json,
            '{"affected_ids":{"copy_ids":[%d],"loan_ids":[],"student_ids":[]},"message":"操作成功。",'
            '"operation_id":%d,"request_id":"%s","versions":{"COPY:%d":1}}'
            % (resource, result['operation_id'], self.context.request_id, resource))
        operation = Operation.objects.get()
        self.assertEqual((operation.before_fields, operation.after_fields, operation.schema_version),
                         ('{}', '{"COPY:%d":{"marker":"plain"}}' % resource, 1))
        self.assertEqual(self.counts(), (1, 1, 1, 1))

    def test_after_create_runs_after_audit_rows_and_before_the_receipt(self):
        seen = {}

        def hook(operation, identity):
            seen['operation_id'] = operation.pk
            seen['resources'] = list(OperationResource.objects.filter(operation=operation)
                                     .values_list('resource_type', 'resource_id'))
            seen['receipt'] = RequestReceipt.objects.filter(operation=operation).exists()
            seen['atomic'] = connections['default'].in_atomic_block
            seen['identity'] = (identity.account_id, identity.operator_id, identity.operator_name)

        with patch.dict(commands.COMMAND_POLICIES, {'REPAIR': MarkerPolicy(hook)}):
            result = execute('REPAIR', {'marker': 'hooked'}, self.context)
            self.assertEqual(seen, {'operation_id': result['operation_id'],
                'resources': [('COPY', result['affected_ids']['copy_ids'][0])], 'receipt': False,
                'atomic': True, 'identity': (self.account.pk, self.operator.pk, '模拟管理员')})
            # A replay short-circuits on the receipt, so the hook never runs twice.
            self.assertEqual(execute('REPAIR', {'marker': 'hooked'}, self.context), result)
        self.assertEqual(self.counts(), (1, 1, 1, 1))

        def explode(*args):
            raise RuntimeError('fault')

        for domain in (MarkerPolicy(explode), MarkerPolicy(42)):
            with self.subTest(hook=domain.after_create), patch.dict(
                    commands.COMMAND_POLICIES, {'REPAIR': domain}), self.assertLogs('library_core.commands', 'ERROR'):
                with self.assertRaises(DomainError) as error:
                    execute('REPAIR', {'marker': str(domain.after_create)}, replace(
                        self.context, request_id=str(uuid4())))
            self.assertEqual((error.exception.code, error.exception.status), ('INTERNAL_ERROR', 500))
            self.assertFalse(connections['default'].in_atomic_block)
            self.assertEqual(self.counts(), (1, 1, 1, 1))

    def test_replay_checks_receipt_before_policy_and_identity_names_are_not_digest(self):
        result = execute('REPAIR', {'marker': 'same'}, self.context)
        Operator.objects.filter(pk=self.operator.pk).update(name='另一快照名')
        with patch.object(MarkerPolicy, 'apply', side_effect=AssertionError('must not run')):
            self.assertEqual(execute('REPAIR', {'marker': 'same'}, self.context), result)
        self.assertEqual(self.counts(), (1, 1, 1, 1))
        for payload, context in [({'marker': ' same '}, self.context),
                                 ({'marker': 'same'}, replace(self.context, expected_versions={'COPY:1': 2}))]:
            with self.assertRaises(DomainError) as error:
                execute('REPAIR', payload, context)
            self.assertEqual(error.exception.code, 'IDEMPOTENCY_CONFLICT')

    def test_accounts_have_separate_request_ids_and_receipts(self):
        result = execute('REPAIR', {'marker': 'one'}, self.context)
        other = get_user_model().objects.create_user('other')
        with self.assertRaises(DomainError) as error:
            query('request_receipt', {'request_id': self.context.request_id}, other)
        self.assertEqual((error.exception.code, error.exception.status), ('NOT_FOUND', 404))
        second = execute('REPAIR', {'marker': 'two'}, replace(self.context, account=other))
        self.assertNotEqual(second['operation_id'], result['operation_id'])

    def test_identity_precedence_and_lock_inside_revalidation(self):
        for context, code in [(replace(self.context, account=AnonymousUser()), 'AUTH_REQUIRED'),
                              (replace(self.context, operator_id=None), 'OPERATOR_REQUIRED')]:
            with self.assertRaises(DomainError) as error:
                execute('unknown', [], context)
            self.assertEqual(error.exception.code, code)
        def deactivate():
            Operator.objects.using('default').filter(pk=self.operator.pk).update(active=False)
            return datetime.now(timezone.utc)
        with patch('library_core.commands.server_now', side_effect=deactivate):
            with self.assertRaises(DomainError) as error:
                execute('REPAIR', {'marker': 'blocked'}, self.context)
        self.assertEqual(error.exception.code, 'OPERATOR_REQUIRED')
        self.assertEqual(self.counts(), (0, 0, 0, 0))
        get_user_model().objects.filter(pk=self.account.pk).update(is_active=False)
        with self.assertRaises(DomainError) as error:
            execute('REPAIR', {'marker': 'blocked'}, self.context)
        self.assertEqual(error.exception.code, 'AUTH_REQUIRED')
        with self.assertRaises(DomainError) as error:
            query('request_receipt', {'request_id': self.context.request_id}, self.account)
        self.assertEqual(error.exception.code, 'AUTH_REQUIRED')

    def test_basic_validation_and_domain_rejections_do_not_write(self):
        for payload, context in [({}, self.context), ({'marker': 'x', 'unknown': True}, self.context),
                ({'marker': ' '}, self.context), ({'marker': 'x'}, replace(self.context, request_id='bad')),
                ({'marker': 'x'}, replace(self.context, expected_versions='{}'))]:
            with self.subTest(payload=payload), self.assertRaises(DomainError):
                execute('REPAIR', payload, context)
        self.assertEqual(self.counts(), (0, 0, 0, 0))
        execute('REPAIR', {'marker': 'x'}, self.context)
        with self.assertRaises(DomainError) as error:
            execute('REPAIR', {'marker': 'x'}, replace(self.context, request_id=str(uuid4())))
        self.assertEqual((error.exception.code, error.exception.status), ('INVALID_INPUT', 409))
        self.assertEqual(self.counts(), (1, 1, 1, 1))

    def test_faults_after_state_before_operation_after_operation_and_before_receipt_rollback(self):
        for target in ['library_core.commands.Operation.objects',
                       'library_core.commands.OperationResource.objects',
                       'library_core.commands.RequestReceipt.objects']:
            with self.subTest(target=target), patch(target) as manager:
                # Receipt lookup must still run; inject only at insert.
                if target.endswith('RequestReceipt.objects'):
                    manager.using.return_value.filter.return_value.first.return_value = None
                manager.using.return_value.create.side_effect = RuntimeError('fault')
                manager.using.return_value.bulk_create.side_effect = RuntimeError('fault')
                with self.assertLogs('library_core.commands', level='ERROR'):
                    with self.assertRaises(DomainError) as error:
                        execute('REPAIR', {'marker': 'rollback'}, self.context)
                self.assertEqual(error.exception.code, 'INTERNAL_ERROR')
            self.assertEqual(self.counts(), (0, 0, 0, 0))
        execute('REPAIR', {'marker': 'rollback'}, self.context)
        self.assertEqual(self.counts(), (1, 1, 1, 1))

    def test_unrelated_integrity_failure_is_internal_not_duplicate(self):
        with patch.object(MarkerPolicy, 'apply', side_effect=IntegrityError('unrelated')):
            with self.assertLogs('library_core.commands', level='ERROR'):
                with self.assertRaises(DomainError) as error:
                    execute('REPAIR', {'marker': 'x'}, self.context)
        self.assertEqual(error.exception.code, 'INTERNAL_ERROR')
        self.assertNotIn('unrelated', str(error.exception))

    def test_server_output_failures_are_internal_and_rollback(self):
        for mutation in [commands.Mutation(after_fields={'bad': object()}),
                         commands.Mutation(message='\ud800')]:
            original = MarkerPolicy.apply
            def malformed(policy, *args):
                original(policy, *args)
                return mutation
            with patch.object(MarkerPolicy, 'apply', malformed), self.assertLogs('library_core.commands', level='ERROR'):
                with self.assertRaises(DomainError) as error:
                    execute('REPAIR', {'marker': 'bad-output'}, self.context)
            self.assertEqual((error.exception.code, error.exception.status), ('INTERNAL_ERROR', 500))
            self.assertFalse(connections['default'].in_atomic_block)
            self.assertEqual(self.counts(), (0, 0, 0, 0))

    def test_query_runtime_malformed_output_and_stored_receipt_are_internal(self):
        for policy in [lambda *args: (_ for _ in ()).throw(RuntimeError('secret')),
                       lambda *args: {'bad': object()}, lambda *args: []]:
            with patch.dict(queries.QUERY_POLICIES, {'bad': policy}), self.assertLogs('library_core.queries', level='ERROR'):
                with self.assertRaises(DomainError) as error:
                    query('bad', {}, self.account)
            self.assertEqual((error.exception.code, error.exception.status), ('INTERNAL_ERROR', 500))
            self.assertFalse(connections['read'].in_atomic_block)
        # Simulate a malformed historical receipt at insertion. Updates are now
        # rejected by database triggers, including raw SQL.
        create_receipt = RequestReceipt.objects.create

        def malformed_receipt(**values):
            return create_receipt(**dict(values, result_json='bad'))

        with patch('library_core.commands.RequestReceipt.objects.using') as manager:
            manager.return_value.create.side_effect = malformed_receipt
            manager.return_value.filter.return_value.first.return_value = None
            execute('REPAIR', {'marker': 'receipt'}, self.context)
        for call, logger in [(lambda: query('request_receipt', {'request_id': self.context.request_id}, self.account), 'library_core.queries'),
                              (lambda: execute('REPAIR', {'marker': 'receipt'}, self.context), 'library_core.commands')]:
            with self.assertLogs(logger, level='ERROR'), self.assertRaises(DomainError) as error:
                call()
            self.assertEqual(error.exception.code, 'INTERNAL_ERROR')

    def test_positional_upsert_cannot_overwrite_audit_or_receipt(self):
        execute('REPAIR', {'marker': 'immutable-positional'}, self.context)
        for model, field, changed in [(Operation, 'operator_name', 'changed'),
                                      (RequestReceipt, 'result_json', '{}')]:
            item = model.objects.get()
            original = getattr(item, field)
            setattr(item, field, changed)
            with self.assertRaises(TypeError):
                model.objects.bulk_create([item], None, False, True, [field], ['id'])
            item.refresh_from_db()
            self.assertEqual(getattr(item, field), original)

    def test_read_alias_same_file_deferred_query_only_and_migrations_blocked(self):
        primary, read = connections['default'], connections['read']
        self.assertEqual(Path(primary.settings_dict['NAME']).resolve(), Path(read.settings_dict['NAME']).resolve())
        self.assertTrue(Path(primary.settings_dict['NAME']).is_file())
        self.assertEqual(read.settings_dict['OPTIONS']['transaction_mode'], 'DEFERRED')
        self.assertFalse(router.allow_migrate('read', 'library_core'))
        with read.cursor() as cursor:
            cursor.execute('PRAGMA query_only')
            self.assertEqual(cursor.fetchone(), (1,))
            cursor.execute('PRAGMA busy_timeout')
            self.assertEqual(cursor.fetchone(), (5000,))
        with self.assertRaises(Exception):
            Group.objects.using('read').create(name='forbidden')
        Group.objects.create(name='permitted')

    def test_query_clock_snapshot_and_no_lazy_output(self):
        # A concurrent writer can acquire IMMEDIATE but cannot commit until this
        # response releases the read snapshot. Count/list must remain consistent.
        writer_locked = threading.Event()
        writer_done = threading.Event()
        failures = []
        def writer():
            connection = sqlite3.connect(connections['default'].settings_dict['NAME'], timeout=5)
            try:
                connection.execute('BEGIN IMMEDIATE')
                connection.execute("INSERT INTO auth_group(name) VALUES ('later')")
                writer_locked.set()
                connection.commit()
            except Exception as error:
                failures.append(error)
            finally:
                connection.close()
                writer_done.set()
        threads = []
        def projection(filters, account, instant, today):
            total = Group.objects.using('read').count()
            thread = threading.Thread(target=writer)
            threads.append(thread)
            thread.start()
            self.assertTrue(writer_locked.wait(3))
            self.assertFalse(writer_done.is_set())
            return {'as_of': instant.isoformat(), 'today': today.isoformat(),
                    'items': list(Group.objects.using('read').values('id', 'name')), 'total': total}
        instant = datetime(2026, 12, 10, 16, 1, tzinfo=timezone.utc)
        with patch.dict(queries.QUERY_POLICIES, {'neutral': projection}), patch(
                'library_core.queries.server_now', return_value=instant) as clock:
            result = query('neutral', {}, self.account)
        for thread in threads:
            thread.join(6)
        self.assertFalse(failures)
        self.assertTrue(writer_done.is_set())
        self.assertEqual((result['total'], result['items'], result['today']), (0, [], '2026-12-11'))
        clock.assert_called_once_with()
        self.assertEqual(Group.objects.count(), 1)
        with patch.dict(queries.QUERY_POLICIES, {'lazy': lambda *args: {'items': Group.objects.using('read').all()}}):
            with self.assertRaises(DomainError):
                query('lazy', {}, self.account)

    def test_real_independent_connection_concurrent_commands(self):
        for same_request in [False, True]:
            responses, failures, identifiers = [], [], []
            barrier = threading.Barrier(2)
            marker = 'shared-' + str(same_request)
            def submit(index):
                try:
                    context = replace(self.context, request_id=self.context.request_id if same_request else str(uuid4()))
                    connections['default'].ensure_connection()
                    identifiers.append(id(connections['default'].connection))
                    barrier.wait(5)
                    try:
                        responses.append(execute('REPAIR', {'marker': marker}, context))
                    except DomainError as error:
                        responses.append(error.as_dict())
                except Exception as error:
                    failures.append(error)
                finally:
                    connections.close_all()
            threads = [threading.Thread(target=submit, args=(index,)) for index in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(12)
                self.assertFalse(thread.is_alive())
            self.assertFalse(failures)
            self.assertEqual(len(set(identifiers)), 2)
            if same_request:
                self.assertEqual(responses[0], responses[1])
                self.assertTrue(all('operation_id' in item for item in responses))
            else:
                self.assertEqual(sum('operation_id' in item for item in responses), 1)
                self.assertEqual([item['code'] for item in responses if 'code' in item], ['INVALID_INPUT'])
            self.assertEqual(self.counts(), (1 + int(same_request),) * 4)

    def test_lock_timeout_is_busy_and_same_id_can_retry(self):
        holder = sqlite3.connect(connections['default'].settings_dict['NAME'], timeout=0)
        try:
            holder.execute('BEGIN IMMEDIATE')
            start = time.monotonic()
            with self.assertRaises(DomainError) as error:
                execute('REPAIR', {'marker': 'busy'}, self.context)
            elapsed = time.monotonic() - start
            self.assertEqual((error.exception.code, error.exception.status, error.exception.retryable),
                             ('BUSY', 503, True))
            self.assertGreaterEqual(elapsed, 4.5)
            self.assertLess(elapsed, 8)
            self.assertEqual(self.counts(), (0, 0, 0, 0))
        finally:
            holder.rollback()
            holder.close()
        execute('REPAIR', {'marker': 'busy'}, self.context)
        self.assertEqual(self.counts(), (1, 1, 1, 1))
