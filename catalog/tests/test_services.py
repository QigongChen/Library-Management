from dataclasses import replace
from datetime import datetime, timezone
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import IntegrityError
from django.test import TransactionTestCase

from accounts.models import Operator
from accounts.operator_context import OperatorContext
from catalog.commands import RegisterCopy
from catalog.models import BookCopy
from catalog.queries import project_copy
from library_core.commands import execute
from library_core.errors import DomainError
from library_core.models import Operation, OperationResource, RequestReceipt
from library_core.queries import query
from library_core.serialization import loads_object


class CatalogServicesTests(TransactionTestCase):
    databases = {'default', 'read'}

    def setUp(self):
        self.account = get_user_model().objects.create_user('catalog-shared')
        self.operator = Operator.objects.create(name='模拟管理员甲', student_no='007')
        self.context = OperatorContext(self.account, self.operator.pk, str(uuid4()), {})
        self.payload = {'copy_code': ' 007 ', 'title': ' 测试书 ', 'author': ' 模拟作者 '}

    def register(self, **changes):
        return execute('REGISTER_COPY', dict(self.payload, **changes), self.context)

    def counts(self):
        return tuple(model.objects.count() for model in (BookCopy, Operation, OperationResource, RequestReceipt))

    def test_register_audits_exact_business_fields_and_utc_identity(self):
        instant = datetime(2026, 12, 10, 16, 1, tzinfo=timezone.utc)
        with patch('library_core.commands.server_now', return_value=instant) as clock:
            result = self.register()
        clock.assert_called_once_with()
        copy = BookCopy.objects.get()
        self.assertEqual((copy.copy_code, copy.title, copy.author, copy.condition, copy.is_effective, copy.version),
                         ('007', '测试书', '模拟作者', 'GOOD', True, 1))
        self.assertEqual(self.counts(), (1, 1, 1, 1))
        operation = Operation.objects.get()
        self.assertEqual((operation.kind, operation.operator_name, operation.operator_student_no, operation.occurred_at),
                         ('REGISTER_COPY', '模拟管理员甲', '007', instant))
        self.assertEqual(loads_object(operation.input), self.payload)
        self.assertEqual(loads_object(operation.before_fields), {})
        self.assertEqual(loads_object(operation.after_fields), {f'COPY:{copy.pk}': {
            'copy_code': '007', 'title': '测试书', 'author': '模拟作者', 'condition': 'GOOD', 'is_effective': True}})
        self.assertEqual(result, {'operation_id': operation.pk, 'request_id': self.context.request_id,
            'affected_ids': {'copy_ids': [copy.pk], 'student_ids': [], 'loan_ids': []},
            'versions': {f'COPY:{copy.pk}': 1}, 'message': '实体册登记成功。'})
        self.assertEqual(list(OperationResource.objects.values_list('resource_type', 'resource_id')), [('COPY', copy.pk)])
        self.assertEqual(query('request_receipt', {'request_id': self.context.request_id}, self.account)['result'], result)

    def test_duplicate_including_ineffective_rejected_same_title_other_code_independent(self):
        self.register()
        self.context = replace(self.context, request_id=str(uuid4()))
        for ineffective in (False, True):
            if ineffective:
                BookCopy.objects.update(is_effective=False)
            with self.assertRaises(DomainError) as error:
                self.register()
            self.assertEqual((error.exception.code, error.exception.status), ('INVALID_INPUT', 409))
            self.assertIn('copy_code', error.exception.field_errors)
            self.assertEqual(self.counts(), (1, 1, 1, 1))
        self.register(copy_code='7')
        self.assertEqual(self.counts(), (2, 2, 2, 2))

    def test_all_empty_overlength_and_nonstring_fields_rejected_without_writes(self):
        for field, maximum in [('copy_code', 64), ('title', 200), ('author', 100)]:
            for value in ['', ' \t\n', '字' * (maximum + 1), None, True, 7, [], {}]:
                with self.subTest(field=field, value=value), self.assertRaises(DomainError) as error:
                    self.register(**{field: value})
                self.assertEqual(error.exception.status, 400)
                self.assertIn(field, error.exception.field_errors)
                self.assertEqual(self.counts(), (0, 0, 0, 0))
        for payload in [dict(self.payload, same_entity_ack=True), {'copy_code': '007'},
                        dict(self.payload, occurred_at='1900'), dict(self.payload, author='\ud800')]:
            with self.assertRaises(DomainError):
                execute('REGISTER_COPY', payload, self.context)
        self.assertEqual(self.counts(), (0, 0, 0, 0))

    def test_exact_lengths_trimmed_and_leading_zeroes_preserved(self):
        self.register(copy_code=' 0' + 'x' * 63 + ' ', title='书' * 200, author='人' * 100)
        copy = BookCopy.objects.get()
        self.assertEqual(len(copy.copy_code), 64)
        self.assertTrue(copy.copy_code.startswith('0'))

    def test_idempotency_exact_payload_and_versions_and_operator(self):
        result = self.register()
        self.assertEqual(self.register(), result)
        other_operator = Operator.objects.create(name='模拟乙', student_no='008')
        for context, payload in [(self.context, dict(self.payload, title='测试书')),
                (replace(self.context, expected_versions={'COPY:1': 1}), self.payload),
                (replace(self.context, operator_id=other_operator.pk), self.payload)]:
            with self.assertRaises(DomainError) as error:
                execute('REGISTER_COPY', payload, context)
            self.assertEqual(error.exception.code, 'IDEMPOTENCY_CONFLICT')
        self.assertEqual(self.counts(), (1, 1, 1, 1))

    def test_versions_without_the_same_entity_declaration_are_rejected(self):
        with self.assertRaises(DomainError) as error:
            execute('REGISTER_COPY', self.payload, replace(self.context, expected_versions={'COPY:1': 1}))
        self.assertEqual((error.exception.status, list(error.exception.field_errors)),
                         (400, ['same_entity_ack']))
        self.assertEqual(self.counts(), (0, 0, 0, 0))

    def test_direct_auth_and_invalid_operator_rejected_without_writes(self):
        for context, code in [(replace(self.context, account=AnonymousUser()), 'AUTH_REQUIRED'),
                              (replace(self.context, operator_id=None), 'OPERATOR_REQUIRED')]:
            with self.assertRaises(DomainError) as error:
                execute('REGISTER_COPY', self.payload, context)
            self.assertEqual(error.exception.code, code)
        Operator.objects.update(active=False)
        with self.assertRaises(DomainError) as error:
            self.register()
        self.assertEqual(error.exception.code, 'OPERATOR_REQUIRED')
        self.assertEqual(self.counts(), (0, 0, 0, 0))

    def test_state_operation_resource_receipt_faults_rollback_and_original_id_retries(self):
        for target in ['library_core.commands.Operation.objects', 'library_core.commands.OperationResource.objects',
                       'library_core.commands.RequestReceipt.objects']:
            with self.subTest(target=target), patch(target) as manager:
                if target.endswith('RequestReceipt.objects'):
                    manager.using.return_value.filter.return_value.first.return_value = None
                manager.using.return_value.create.side_effect = RuntimeError('injected')
                manager.using.return_value.bulk_create.side_effect = RuntimeError('injected')
                with self.assertLogs('library_core.commands', level='ERROR'):
                    with self.assertRaises(DomainError) as error:
                        self.register()
                self.assertEqual(error.exception.code, 'INTERNAL_ERROR')
            self.assertEqual(self.counts(), (0, 0, 0, 0))
        self.register()
        self.assertEqual(BookCopy.objects.get().version, 1)

    def test_unrelated_integrity_error_remains_internal(self):
        with patch.object(RegisterCopy, 'apply', side_effect=IntegrityError('unrelated constraint')):
            with self.assertLogs('library_core.commands', level='ERROR'):
                with self.assertRaises(DomainError) as error:
                    self.register()
        self.assertEqual(error.exception.code, 'INTERNAL_ERROR')
        self.assertEqual(self.counts(), (0, 0, 0, 0))

    def test_database_condition_and_positive_version_constraints(self):
        for fields in [{'condition': 'AVAILABLE'}, {'version': 0}]:
            with self.assertRaises(IntegrityError):
                BookCopy.objects.create(copy_code='bad', title='书', author='作者', **fields)

    def test_copies_projection_filters_and_ineffective_exclusion(self):
        copies = [BookCopy.objects.create(copy_code=code, title=title, author='模拟作者', condition=condition,
                                          is_effective=effective)
                  for code, title, condition, effective in [
                    ('007', '故事上册', 'GOOD', True), ('7', '故事下册', 'DAMAGED', True),
                    ('008', '科普', 'LOST', True), ('009', '故事旧册', 'GOOD', False)]]
        result = query('copies', {}, self.account)
        self.assertEqual(set(result), {'as_of', 'today', 'items', 'total', 'page', 'page_size'})
        self.assertEqual((result['total'], result['page'], result['page_size']), (3, 1, 20))
        self.assertEqual([item['copy_id'] for item in result['items']], [copy.pk for copy in reversed(copies[:3])])
        for item, reasons in zip(result['items'], [['LOST'], ['DAMAGED'], []]):
            self.assertEqual(set(item), {'copy_id', 'copy_code', 'title', 'author', 'condition', 'version',
                                        'is_available', 'unavailable_reasons', 'current_loan_id'})
            self.assertEqual(item['unavailable_reasons'], reasons)
            self.assertEqual(item['is_available'], not reasons)
            self.assertIsNone(item['current_loan_id'])
        self.assertEqual(query('copies', {'copy_code': '007', 'title': '故事'}, self.account)['total'], 1)
        self.assertEqual(query('copies', {'copy_code': '007', 'title': '科普'}, self.account)['total'], 0)
        self.assertEqual(query('copies', {'title': '故事'}, self.account)['total'], 2)
        self.assertEqual(query('copies', {'copy_code': '', 'title': ''}, self.account)['total'], 3)

    def test_pagination_defaults_cap_and_invalid_unknown_filters(self):
        BookCopy.objects.bulk_create([BookCopy(copy_code=str(index), title='书', author='作者') for index in range(105)])
        result = query('copies', {'page_size': '200', 'page': '2'}, self.account)
        self.assertEqual((result['total'], result['page_size'], len(result['items'])), (105, 100, 5))
        self.assertEqual(len(query('copies', {}, self.account)['items']), 20)
        self.assertEqual(query('copies', {'page': 999}, self.account)['items'], [])
        for filters in [{'unknown': ''}, {'page': 0}, {'page': True}, {'page_size': '-1'}, {'page': '１'},
                        {'title': None}, {'copy_code': 'x' * 65}, {'page': '9' * 5000}]:
            with self.subTest(filters=filters), self.assertRaises(DomainError) as error:
                query('copies', filters, self.account)
            self.assertEqual(error.exception.status, 400)

    def test_projection_future_loan_order_is_only_pure_projection(self):
        for condition, expected in [('GOOD', ['ON_LOAN']), ('DAMAGED', ['DAMAGED', 'ON_LOAN']),
                                    ('LOST', ['LOST', 'ON_LOAN'])]:
            copy = BookCopy(id=12, copy_code='007', title='书', author='作者', condition=condition)
            item = project_copy(copy, 42)
            self.assertEqual(item['unavailable_reasons'], expected)
            self.assertEqual(item['current_loan_id'], 42)
            self.assertFalse(item['is_available'])

    def test_page_numeric_string_and_integer_range_boundaries_match(self):
        from catalog.validation import positive_page
        for value in (1, 999999999, 1000000000, 2147483647):
            self.assertEqual(positive_page(value, 'page'), positive_page(str(value), 'page'))
        for value in (0, 2147483648):
            for representation in (value, str(value)):
                with self.assertRaises(DomainError):
                    positive_page(representation, 'page')
        for value in ('２', '1.0', '9' * 5000):
            with self.assertRaises(DomainError):
                positive_page(value, 'page')
