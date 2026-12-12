"""Run the same supplementary checks on untouched accepted X/Y source copies.

Usage: python reassess_xy.py --group X --source PATH_TO_X
No historical conversation or first-review measurements are reconstructed.
"""
import argparse
from dataclasses import replace
import os
from pathlib import Path
import sys
from unittest.mock import patch
from uuid import uuid4

parser = argparse.ArgumentParser()
parser.add_argument('--group', choices=['X', 'Y'], required=True)
parser.add_argument('--source', type=Path, required=True)
args = parser.parse_args()
source = args.source.resolve()
sys.path.insert(0, str(source))
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'
import django
django.setup()

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import Client, TransactionTestCase
from django.test.runner import DiscoverRunner
from accounts.models import Operator
from accounts.operator_context import OperatorContext
from library_core.commands import execute
from library_core.errors import DomainError
from library_core.models import Operation, OperationResource, RequestReceipt
from library_core.queries import query
from library_core.serialization import loads_object

if args.group == 'X':
    from catalog.models import BookCopy as Entity
    COMMAND, QUERY, URL = 'REGISTER_COPY', 'copies', '/copies'
    PAYLOAD = {'copy_code': '007', 'title': '共同审查%_甲', 'author': '作者'}
    KEY, NAME, LIMIT_FIELD, LIMIT = 'copy_code', 'title', 'copy_code', 64
    ITEM_ID = 'copy_id'
else:
    from students.models import Student as Entity
    COMMAND, QUERY, URL = 'REGISTER_STUDENT', 'students', '/students/register'
    PAYLOAD = {'class_name': '共同审查班', 'student_no': '007', 'name': '共同审查%_甲'}
    KEY, NAME, LIMIT_FIELD, LIMIT = 'student_no', 'name', 'class_name', 64
    ITEM_ID = 'student_id'


class UniformAcceptedSourceChecks(TransactionTestCase):
    databases = {'default', 'read'}

    def setUp(self):
        self.account = get_user_model().objects.create_user('supplementary-review')
        self.operator = Operator.objects.create(name='复核管理员', student_no='audit')
        self.context = OperatorContext(self.account, self.operator.pk, str(uuid4()), {})

    def register(self, payload=None, context=None):
        return execute(COMMAND, PAYLOAD if payload is None else payload,
                       context or replace(self.context, request_id=str(uuid4())))

    def counts(self):
        return tuple(model.objects.count() for model in
                     (Entity, Operation, OperationResource, RequestReceipt))

    def test_01_trim_and_leading_zero(self):
        self.register({key: ' ' + value + ' ' for key, value in PAYLOAD.items()})
        self.assertEqual(getattr(Entity.objects.get(), KEY), '007')
        self.assertEqual(self.counts(), (1, 1, 1, 1))

    def test_02_blank_and_nontext_rejected(self):
        for value in ('  ', 7):
            with self.subTest(value=value), self.assertRaises(DomainError):
                self.register(dict(PAYLOAD, **{KEY: value}))
        self.assertEqual(self.counts(), (0, 0, 0, 0))

    def test_03_unique_and_same_name_allowed(self):
        self.register()
        with self.assertRaises(DomainError):
            self.register(dict(PAYLOAD, **{NAME: '另一名称'}))
        self.register(dict(PAYLOAD, **{KEY: '008'}))
        self.assertEqual(self.counts(), (2, 2, 2, 2))

    def test_04_literal_substring_and_combined_filter(self):
        self.register()
        self.register(dict(PAYLOAD, **{KEY: '008', NAME: '普通名称'}))
        result = query(QUERY, {KEY: '007', NAME: '%_'}, self.account)
        self.assertEqual(result['total'], 1)
        self.assertEqual(result['items'][0][KEY], '007')

    def test_05_anonymous_and_missing_operator_rejected(self):
        with self.assertRaises(DomainError) as caught:
            self.register(context=replace(self.context, account=AnonymousUser()))
        self.assertEqual(caught.exception.code, 'AUTH_REQUIRED')
        with self.assertRaises(DomainError) as caught:
            self.register(context=replace(self.context, operator_id=None))
        self.assertEqual(caught.exception.code, 'OPERATOR_REQUIRED')
        self.assertEqual(self.counts(), (0, 0, 0, 0))

    def test_06_http_login_and_csrf(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.get(URL).status_code, 302)
        client.force_login(self.account)
        self.assertEqual(client.post(URL, {}).status_code, 403)

    def test_07_idempotence_and_content_conflict(self):
        result = self.register(context=self.context)
        self.assertEqual(self.register(context=self.context), result)
        with self.assertRaises(DomainError) as caught:
            self.register(dict(PAYLOAD, **{NAME: '改动'}), self.context)
        self.assertEqual(caught.exception.code, 'IDEMPOTENCY_CONFLICT')
        self.assertEqual(self.counts(), (1, 1, 1, 1))

    def test_08_receipt_failure_rolls_back_four_tables(self):
        with patch('library_core.commands.RequestReceipt.objects') as manager:
            manager.using.return_value.filter.return_value.first.return_value = None
            manager.using.return_value.create.side_effect = RuntimeError('audit probe')
            with self.assertLogs('library_core.commands', level='ERROR'), self.assertRaises(DomainError):
                self.register(context=self.context)
        self.assertEqual(self.counts(), (0, 0, 0, 0))
        self.register(context=self.context)
        self.assertEqual(self.counts(), (1, 1, 1, 1))

    def test_09_queries_use_read_connection(self):
        self.register()
        with self.assertNumQueries(0, using='default'):
            self.assertEqual(query(QUERY, {}, self.account)['total'], 1)

    def test_10_shared_pagination_envelope(self):
        self.register()
        result = query(QUERY, {}, self.account)
        self.assertEqual(set(result), {'as_of', 'today', 'items', 'total', 'page', 'page_size'})
        self.assertIn(ITEM_ID, result['items'][0])

    def test_11_page_size_and_past_last_page(self):
        self.register()
        result = query(QUERY, {'page_size': '1', 'page': '2'}, self.account)
        self.assertEqual((result['total'], result['page_size'], result['items']), (1, 1, []))

    def test_12_new_registration_has_effective_snapshot(self):
        self.register()
        entity = Entity.objects.get()
        self.assertTrue(entity.is_effective)
        snapshots = loads_object(Operation.objects.get().after_fields)
        self.assertTrue(next(iter(snapshots.values()))['is_effective'])

    def test_13_duplicate_uses_shared_error_code(self):
        self.register()
        with self.assertRaises(DomainError) as caught:
            self.register()
        self.assertEqual((caught.exception.code, caught.exception.status), ('INVALID_INPUT', 409))

    def test_14_contract_field_limit_after_trim(self):
        self.register(dict(PAYLOAD, **{LIMIT_FIELD: ' ' + '班' * LIMIT + ' '}))
        with self.assertRaises(DomainError):
            self.register(dict(PAYLOAD, **{LIMIT_FIELD: '班' * (LIMIT + 1)}))

    def test_15_browser_does_not_truncate_raw_business_fields(self):
        client = Client()
        client.force_login(self.account)
        response = client.get(URL)
        form = response.context['form']
        for field in PAYLOAD:
            self.assertNotIn('maxlength', form[field].field.widget.attrs)

    def test_16_http_unknown_filter_rejected(self):
        client = Client()
        client.force_login(self.account)
        path = '/copies' if args.group == 'X' else '/students'
        self.assertEqual(client.get(path, {'unknown': 'x'}).status_code, 400)


if __name__ == '__main__':
    print('Supplementary accepted-source reassessment. Not original first review.', flush=True)
    print('Group:', args.group, 'Source:', source, flush=True)
    print('Python:', sys.version, 'Django:', django.get_version(), flush=True)
    failures = DiscoverRunner(verbosity=2, interactive=False).run_tests(['__main__'])
    raise SystemExit(bool(failures))
