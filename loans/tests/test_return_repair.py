from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connections
from django.test import Client, TransactionTestCase
from django.urls import reverse

from accounts.models import Operator
from accounts.operator_context import OperatorContext, build_operator_context
from accounts.tests.test_auth import FormParser
from catalog.models import BookCopy
from library_core.commands import execute
from library_core.errors import DomainError
from library_core.models import Operation, OperationResource, RequestReceipt
from library_core.queries import query
from library_core.serialization import loads_object
from loans.models import Loan
from students.models import Student


class ReturnRepairTests(TransactionTestCase):
    databases = {'default', 'read'}
    instant = datetime(2026, 12, 11, 16, 1, 2, tzinfo=timezone.utc)

    def setUp(self):
        self.account = get_user_model().objects.create_user('return-shared')
        self.operator = Operator.objects.create(name='归还管理员', student_no='007')
        self.repair_operator = Operator.objects.create(name='修复管理员', student_no='008')
        self.copy = BookCopy.objects.create(copy_code='007', title='模拟图书', author='作者')
        self.student = Student.objects.create(class_name='一班', student_no='007', name='模拟学生')
        self.loan = Loan.objects.create(copy=self.copy, student=self.student,
            borrowed_on=date(2026, 11, 27), due_on=date(2026, 12, 11))
        self.loan_key = f'LOAN:{self.loan.pk}'
        self.copy_key = f'COPY:{self.copy.pk}'
        self.student_key = f'STUDENT:{self.student.pk}'
        self.return_payload = {'loan_id': self.loan.pk, 'return_condition': 'GOOD', 'damage_note': ''}
        self.repair_payload = {'copy_id': self.copy.pk}
        self.return_context = OperatorContext(self.account, self.operator.pk, str(uuid4()), self.versions())

    def versions(self):
        for record in (self.copy, self.student, self.loan):
            record.refresh_from_db()
        return {self.copy_key: self.copy.version, self.student_key: self.student.version,
                self.loan_key: self.loan.version}

    def repair_context(self):
        return OperatorContext(self.account, self.repair_operator.pk, str(uuid4()),
                               {self.copy_key: self.versions()[self.copy_key]})

    def state(self):
        return tuple(list(model.objects.order_by('pk').values()) for model in (
            Loan, BookCopy, Student, Operation, OperationResource, RequestReceipt))

    def reject(self, code, command, payload, context, *, field=None):
        before = self.state()
        with self.assertRaises(DomainError) as rejected:
            execute(command, payload, context)
        self.assertEqual(rejected.exception.code, code)
        if field:
            self.assertIn(field, rejected.exception.field_errors)
        self.assertEqual(self.state(), before)

    def test_overdue_good_return_releases_one_slot_and_only_snapshots_changes(self):
        other_copy = BookCopy.objects.create(copy_code='009', title='另一册', author='作者')
        Loan.objects.create(copy=other_copy, student=self.student,
                            borrowed_on=date(2026, 12, 10), due_on=date(2026, 12, 24))
        with patch('library_core.queries.server_now', return_value=self.instant):
            confirmed = query('return_form', {'loan_id': self.loan.pk}, self.account)
            self.assertEqual(confirmed['as_of'], self.instant.isoformat())
            self.assertEqual(confirmed['today'], '2026-12-12')
            self.assertTrue(confirmed['can_return'])
            self.assertEqual(confirmed['copy']['current_loan_id'], self.loan.pk)
            self.assertEqual(confirmed['student']['active_loan_count'], 2)
            self.assertTrue(confirmed['student']['has_overdue'])
            self.assertEqual(confirmed['versions'], self.return_context.expected_versions)
            with patch('library_core.commands.server_now', return_value=self.instant) as clock:
                result = execute('RETURN', self.return_payload, self.return_context)
                clock.assert_called_once_with()
            student = query('students', {'student_no': '007'}, self.account)['items'][0]
            self.assertEqual(student['active_loan_count'], 1)
            self.assertFalse(student['has_overdue'])
            self.assertIsNone(student['borrow_block_code'])
            copy = query('copies', {'copy_code': '007'}, self.account)['items'][0]
            self.assertTrue(copy['is_available'])
            self.assertIsNone(copy['current_loan_id'])
            self.assertEqual(query('loans', {'status': 'ACTIVE', 'copy_id': self.copy.pk}, self.account)['total'], 0)
            returned = query('loans', {'status': 'RETURNED'}, self.account)['items'][0]
            self.assertFalse(returned['is_overdue'])
            self.assertEqual(returned['overdue_days'], 0)
            self.assertFalse(returned['can_return'])

        self.assertEqual(result['versions'], {self.copy_key: 2, self.student_key: 2, self.loan_key: 2})
        self.versions()
        self.assertEqual(self.loan.status, 'RETURNED')
        self.assertEqual(self.loan.ended_at, self.instant)
        self.assertEqual(self.loan.return_condition, 'GOOD')
        self.assertEqual(self.loan.due_on, date(2026, 12, 11))
        self.assertIsNone(self.loan.damage_note)
        operation = Operation.objects.get()
        self.assertEqual(operation.occurred_at, self.instant)
        self.assertEqual(operation.account_id, self.account.pk)
        self.assertEqual((operation.operator_id, operation.operator_name, operation.operator_student_no),
                         (self.operator.pk, '归还管理员', '007'))
        self.assertEqual(loads_object(operation.before_fields), {self.loan_key: {
            'status': 'ACTIVE', 'ended_at': None, 'return_condition': None}})
        self.assertEqual(loads_object(operation.after_fields), {self.loan_key: {
            'status': 'RETURNED', 'ended_at': self.instant.isoformat(), 'return_condition': 'GOOD'}})
        self.assertEqual(set(operation.resources.values_list('resource_type', 'resource_id')),
                         {('COPY', self.copy.pk), ('STUDENT', self.student.pk)})

    def test_damaged_return_then_repair_retains_history_and_replays_both_receipts(self):
        payload = dict(self.return_payload, return_condition='DAMAGED', damage_note='  封面撕裂\n书角压折  ')
        # Seed a pre-rule receipt containing the historical multiline note.
        # Only its creation uses the old normalizer. Replays use current rules.
        with patch('library_core.commands.server_now', return_value=self.instant), patch(
                'loans.commands.business_text', side_effect=lambda value, field: value.strip()):
            returned = execute('RETURN', payload, self.return_context)
        repair_snapshot = query('repair_form', self.repair_payload, self.account)
        self.assertTrue(repair_snapshot['can_repair'])
        self.assertEqual(repair_snapshot['copy']['unavailable_reasons'], ['DAMAGED'])
        self.assertEqual(repair_snapshot['versions'], {self.copy_key: 2})
        repair_context = self.repair_context()
        repaired = execute('REPAIR', self.repair_payload, repair_context)
        self.assertEqual(repaired['versions'], {self.copy_key: 3})
        self.assertEqual(repaired['affected_ids'], {'copy_ids': [self.copy.pk], 'student_ids': [], 'loan_ids': []})
        self.assertEqual(self.versions(), {self.copy_key: 3, self.student_key: 2, self.loan_key: 2})
        self.assertTrue(query('copies', {}, self.account)['items'][0]['is_available'])
        record = query('loans', {'copy_code': '007'}, self.account)['items'][0]
        self.assertEqual((record['return_condition'], record['damage_note']), ('DAMAGED', '封面撕裂\n书角压折'))
        self.assertEqual(record['ended_at'], self.instant.isoformat())
        return_op, repair_op = Operation.objects.order_by('pk')
        self.assertEqual(loads_object(return_op.input), payload)
        self.assertEqual(loads_object(return_op.before_fields)[self.copy_key], {'condition': 'GOOD'})
        self.assertEqual(loads_object(return_op.after_fields)[self.copy_key], {'condition': 'DAMAGED'})
        self.assertEqual(loads_object(return_op.after_fields)[self.loan_key]['damage_note'], record['damage_note'])
        self.assertEqual(loads_object(repair_op.before_fields), {self.copy_key: {'condition': 'DAMAGED'}})
        self.assertEqual(loads_object(repair_op.after_fields), {self.copy_key: {'condition': 'GOOD'}})
        self.assertEqual(repair_op.operator_id, self.repair_operator.pk)
        self.assertEqual(list(repair_op.resources.values_list('resource_type', 'resource_id')),
                         [('COPY', self.copy.pk)])
        for command, submitted, context, receipt in (
                ('RETURN', payload, self.return_context, returned), ('REPAIR', self.repair_payload, repair_context, repaired)):
            self.assertEqual(execute(command, submitted, context), receipt)
            self.assertEqual(query('request_receipt', {'request_id': context.request_id}, self.account)['result'], receipt)
            changed = dict(submitted, damage_note='书角压折') if command == 'RETURN' else dict(submitted, copy_id=self.copy.pk + 1)
            self.reject('IDEMPOTENCY_CONFLICT', command, changed, context)
        self.assertEqual((Operation.objects.count(), RequestReceipt.objects.count()), (2, 2))

    def test_reject_invalid_return_without_changes(self):
        for note in ('', ' \u3000\n ', '\x00', '封面\n破损', '损' * 1001, 123):
            self.reject('INVALID_INPUT', 'RETURN',
                        dict(self.return_payload, return_condition='DAMAGED', damage_note=note),
                        self.return_context, field='damage_note')
        self.reject('INVALID_INPUT', 'RETURN', dict(self.return_payload, return_condition='LOST'),
                    self.return_context, field='return_condition')
        self.reject('INVALID_INPUT', 'RETURN', dict(self.return_payload, ended_at='2020-01-01'), self.return_context)
        self.reject('INVALID_INPUT', 'RETURN', self.return_payload,
                    replace(self.return_context, expected_versions={self.loan_key: 1}), field='expected_versions')
        self.reject('STALE_VERSION', 'RETURN', self.return_payload,
                    replace(self.return_context, expected_versions=dict(self.versions(), **{self.copy_key: 2})))
        self.reject('AUTH_REQUIRED', 'RETURN', self.return_payload, replace(self.return_context, account=AnonymousUser()))
        self.reject('OPERATOR_REQUIRED', 'RETURN', self.return_payload, replace(self.return_context, operator_id=None))
        BookCopy.objects.filter(pk=self.copy.pk).update(condition='LOST')
        self.reject('COPY_UNAVAILABLE', 'RETURN', self.return_payload, self.return_context)
        Loan.objects.filter(pk=self.loan.pk).update(status='VOIDED')
        self.reject('ALREADY_ENDED', 'RETURN', self.return_payload, self.return_context)
        Student.objects.filter(pk=self.student.pk).update(is_effective=False)
        self.reject('NOT_FOUND', 'RETURN', self.return_payload, self.return_context)

    def test_repair_requires_effective_damaged_copy_without_active_loan_and_current_version(self):
        context = self.repair_context()
        for condition in ('GOOD', 'LOST', 'DAMAGED'):
            BookCopy.objects.filter(pk=self.copy.pk).update(condition=condition)
            snapshot = query('repair_form', self.repair_payload, self.account)
            self.assertFalse(snapshot['can_repair'])
            self.assertEqual(snapshot['repair_block_code'], 'COPY_UNAVAILABLE')
            self.reject('COPY_UNAVAILABLE', 'REPAIR', self.repair_payload, context)
        self.client.force_login(self.account)
        self.assertNotContains(self.client.get('/copies'), reverse('copy-repair', args=[self.copy.pk]))
        Loan.objects.filter(pk=self.loan.pk).update(status='VOIDED')
        self.reject('INVALID_INPUT', 'REPAIR', self.repair_payload,
                    replace(context, expected_versions=self.versions()), field='expected_versions')
        self.reject('STALE_VERSION', 'REPAIR', self.repair_payload,
                    replace(context, expected_versions={self.copy_key: 2}))
        Operator.objects.filter(pk=self.repair_operator.pk).update(active=False)
        self.reject('OPERATOR_REQUIRED', 'REPAIR', self.repair_payload, context)
        Operator.objects.filter(pk=self.repair_operator.pk).update(active=True)
        BookCopy.objects.filter(pk=self.copy.pk).update(is_effective=False)
        self.reject('NOT_FOUND', 'REPAIR', self.repair_payload, context)

    def test_rollback_at_receipt_write_and_same_request_retry_for_each_command(self):
        def fail_after_receipt_write(receipt, *args, **kwargs):
            original_save(receipt, *args, **kwargs)
            raise RuntimeError('after receipt insert')

        original_save = RequestReceipt.save
        commands = [('RETURN', dict(self.return_payload, return_condition='DAMAGED', damage_note='撕裂')),
                    ('REPAIR', self.repair_payload)]
        for command, payload in commands:
            context = self.return_context if command == 'RETURN' else self.repair_context()
            with self.subTest(command=command):
                with patch.object(RequestReceipt, 'save', fail_after_receipt_write), self.assertLogs('library_core.commands', 'ERROR'):
                    self.reject('INTERNAL_ERROR', command, payload, context)
                execute(command, payload, context)
        self.assertEqual((Operation.objects.count(), RequestReceipt.objects.count()), (2, 2))

    def test_two_file_database_connections_finish_loan_only_once(self):
        self.assertTrue(Path(connections['default'].settings_dict['NAME']).is_file())
        barrier = Barrier(2, timeout=5)

        def submit(context):
            connection = connections['default']
            connection.ensure_connection()
            connection_id = id(connection.connection)
            try:
                barrier.wait()
                return connection_id, execute('RETURN', self.return_payload, context)
            except DomainError as error:
                return connection_id, error.code
            finally:
                connections.close_all()

        contexts = [self.return_context, replace(self.return_context, request_id=str(uuid4()))]
        with patch('library_core.commands.server_now', return_value=self.instant), ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(submit, context) for context in contexts]
            outcomes = [future.result(timeout=12) for future in futures]
        self.assertEqual(len({connection_id for connection_id, _ in outcomes}), 2)
        self.assertEqual(sum(isinstance(value, dict) for _, value in outcomes), 1)
        self.assertIn('STALE_VERSION', [value for _, value in outcomes])
        self.assertEqual(self.versions(), {self.copy_key: 2, self.student_key: 2, self.loan_key: 2})
        self.assertEqual((self.loan.status, self.copy.condition), ('RETURNED', 'GOOD'))
        self.assertEqual((Operation.objects.count(), RequestReceipt.objects.count()), (1, 1))

    def test_authenticated_confirmation_correction_replay_receipt_and_repair_links(self):
        client = Client(enforce_csrf_checks=True)
        return_url = reverse('loan-return', args=[self.loan.pk])
        repair_url = reverse('copy-repair', args=[self.copy.pk])
        for url in (return_url, repair_url):
            self.assertEqual(client.get(url).status_code, 302)
        client.force_login(self.account)
        before = self.state()
        filters = {'copy_code': '007', 'title': '', 'class_name': '', 'student_no': '', 'name': ''}
        self.assertContains(client.get('/loans/records', dict(filters, status='ACTIVE')), return_url)
        self.assertNotContains(client.get('/copies'), repair_url)
        confirm = client.get(return_url)
        self.assertEqual(confirm.status_code, 200)
        self.assertContains(confirm, '<button type="submit">确认归还</button>', html=True)
        self.assertEqual(before, self.state())
        fields = self.hidden_fields(confirm)
        self.assertEqual(loads_object(fields['expected_versions']), self.versions())
        self.assertEqual(client.post(return_url, {'return_condition': 'DAMAGED'}).status_code, 403)
        fields.update(return_condition='DAMAGED', damage_note='   ')
        identity_error = client.post(return_url, fields)
        self.assertContains(identity_error, 'OPERATOR_REQUIRED', status_code=400)
        self.assertEqual(self.hidden_fields(identity_error)['request_id'], fields['request_id'])
        fields['operator_id'] = str(self.operator.pk)
        attachment = SimpleUploadedFile('unexpected.txt', b'noop')
        self.assertEqual(client.post(return_url, dict(fields, damage_note='破损', extra=attachment)).status_code, 400)
        correction = client.post(return_url, fields)
        self.assertContains(correction, '破损归还必须填写备注', status_code=400)
        self.assertContains(correction, '<textarea', status_code=400)
        self.assertEqual(self.hidden_fields(correction)['request_id'], fields['request_id'])
        self.assertEqual(before, self.state())
        fields = dict(self.hidden_fields(correction), return_condition='DAMAGED', damage_note='  书角破损  ')
        self.assertContains(correction, f'action="{return_url}"', status_code=400)
        self.assertEqual(loads_object(fields['expected_versions']), self.versions())
        with patch('loans.views.execute', side_effect=DomainError('BUSY', '暂时繁忙。', status=503, retryable=True)):
            temporarily_busy = client.post(return_url, fields)
        self.assertEqual(temporarily_busy.status_code, 503)
        return_retry = self.hidden_fields(temporarily_busy)
        self.assertEqual(without_csrf(return_retry), without_csrf(fields))
        self.assertContains(temporarily_busy, reverse('request-receipt', args=[fields['request_id']]), status_code=503)
        with patch('library_core.commands.server_now', return_value=self.instant):
            returned = client.post(return_url, return_retry)
        self.assertEqual(returned.status_code, 303)
        self.assertEqual(returned['Location'], reverse('request-receipt', args=[fields['request_id']]))
        self.assertContains(client.get(returned['Location']), '归还成功')
        self.assertEqual(client.post(return_url, fields)['Location'], returned['Location'])
        self.assertContains(client.get('/copies'), repair_url)
        self.assertContains(client.get(return_url), 'disabled')

        repair_confirm = client.get(repair_url)
        self.assertContains(repair_confirm, '<button type="submit">确认修复</button>', html=True)
        repair_fields = self.hidden_fields(repair_confirm)
        self.assertEqual(loads_object(repair_fields['expected_versions']), {self.copy_key: 2})
        repair_fields['operator_id'] = str(self.repair_operator.pk)
        with patch('loans.views.execute', side_effect=DomainError('BUSY', '暂时繁忙。', status=503, retryable=True)):
            temporarily_busy = client.post(repair_url, repair_fields)
        self.assertEqual(temporarily_busy.status_code, 503)
        repair_retry = self.hidden_fields(temporarily_busy)
        self.assertEqual(without_csrf(repair_retry), without_csrf(repair_fields))
        repaired = client.post(repair_url, repair_retry)
        self.assertEqual(repaired.status_code, 303)
        self.assertContains(client.get(repaired['Location']), '修复登记成功')
        self.assertEqual(client.post(repair_url, repair_fields)['Location'], repaired['Location'])
        self.assertNotContains(client.get('/copies'), repair_url)
        records = client.get('/loans/records', dict(filters, status='RETURNED'))
        self.assertNotContains(records, return_url)
        self.assertContains(records, '2026-12-12 00:01:02（北京时间）')
        self.assertContains(records, '归还状况 破损')
        self.assertContains(records, '已逾期归还')
        self.assertContains(records, '书角破损')
        client.post('/logout', {'csrfmiddlewaretoken': repair_fields['csrfmiddlewaretoken']})
        for url in (return_url, repair_url, returned['Location'], repaired['Location'], '/loans/records'):
            self.assertEqual(client.get(url).status_code, 302)

    def deactivate_operator_after_precheck(self, *args, **kwargs):
        context = build_operator_context(*args, **kwargs)
        Operator.objects.filter(pk=self.operator.pk).update(active=False)
        return context

    def assert_operator_reselection(self, response):
        parser = OperatorOptionsParser()
        parser.feed(response.content.decode())
        self.assertEqual({option.get('value') for option in parser.options},
                         {'', str(self.repair_operator.pk)})
        self.assertFalse(any('selected' in option for option in parser.options if option.get('value')))

    def test_return_reselects_deactivated_operator_and_corrects_note_with_original_request(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.account)
        url = reverse('loan-return', args=[self.loan.pk])
        fields = self.hidden_fields(client.get(url))
        fields.update(operator_id=str(self.operator.pk), return_condition='DAMAGED', damage_note='  ')
        before = self.state()
        with patch('loans.views.build_operator_context', side_effect=self.deactivate_operator_after_precheck):
            rejected = client.post(url, fields)
        self.assertContains(rejected, 'OPERATOR_REQUIRED', status_code=400)
        self.assert_operator_reselection(rejected)
        retry = self.hidden_fields(rejected)
        self.assertNotIn('operator_id', retry)
        self.assertEqual(without_csrf(retry), {key: value for key, value in without_csrf(fields).items()
                                             if key != 'operator_id'})
        self.assertEqual(self.state(), before)

        retry['operator_id'] = str(self.repair_operator.pk)
        correction = client.post(url, retry)
        self.assertContains(correction, '破损归还必须填写备注', status_code=400)
        self.assertEqual(self.state(), before)
        corrected = self.hidden_fields(correction)
        self.assertEqual(corrected['request_id'], fields['request_id'])
        self.assertEqual(corrected['expected_versions'], fields['expected_versions'])
        corrected.update(return_condition='DAMAGED', damage_note='  封面破损  ')
        result = client.post(url, corrected)
        self.assertEqual(result.status_code, 303)
        self.assertEqual(result['Location'], reverse('request-receipt', args=[fields['request_id']]))
        self.assertEqual(client.post(url, corrected)['Location'], result['Location'])
        self.assertEqual((Operation.objects.count(), RequestReceipt.objects.count()), (1, 1))
        operation = Operation.objects.get()
        self.assertEqual(operation.operator_id, self.repair_operator.pk)
        self.assertEqual(loads_object(operation.input)['damage_note'], '  封面破损  ')
        self.loan.refresh_from_db()
        self.assertEqual((self.loan.status, self.loan.damage_note), ('RETURNED', '封面破损'))

    def test_repair_reselects_deactivated_operator_with_original_request(self):
        execute('RETURN', dict(self.return_payload, return_condition='DAMAGED', damage_note='封面破损'),
                self.return_context)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.account)
        url = reverse('copy-repair', args=[self.copy.pk])
        fields = self.hidden_fields(client.get(url))
        fields['operator_id'] = str(self.operator.pk)
        before = self.state()
        with patch('loans.views.build_operator_context', side_effect=self.deactivate_operator_after_precheck):
            rejected = client.post(url, fields)
        self.assertContains(rejected, 'OPERATOR_REQUIRED', status_code=400)
        self.assert_operator_reselection(rejected)
        retry = self.hidden_fields(rejected)
        self.assertNotIn('operator_id', retry)
        self.assertEqual(without_csrf(retry), {key: value for key, value in without_csrf(fields).items()
                                             if key != 'operator_id'})
        self.assertEqual(self.state(), before)
        retry['operator_id'] = str(self.repair_operator.pk)
        repaired = client.post(url, retry)
        self.assertEqual(repaired.status_code, 303)
        self.assertEqual(repaired['Location'], reverse('request-receipt', args=[fields['request_id']]))
        self.assertEqual(client.post(url, retry)['Location'], repaired['Location'])
        self.assertEqual((Operation.objects.count(), RequestReceipt.objects.count()), (2, 2))
        self.assertEqual(Operation.objects.get(kind='REPAIR').operator_id, self.repair_operator.pk)
        self.copy.refresh_from_db()
        self.loan.refresh_from_db()
        self.assertEqual(self.copy.condition, 'GOOD')
        self.assertEqual((self.loan.status, self.loan.damage_note), ('RETURNED', '封面破损'))

    def test_shared_renew_confirmation_reselects_deactivated_operator(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.account)
        url = reverse('loan-renew', args=[self.loan.pk])
        instant = datetime(2026, 12, 11, 1, tzinfo=timezone.utc)
        with patch('library_core.queries.server_now', return_value=instant), \
                patch('library_core.commands.server_now', return_value=instant):
            fields = self.hidden_fields(client.get(url))
            fields['operator_id'] = str(self.operator.pk)
            before = self.state()
            with patch('loans.views.build_operator_context', side_effect=self.deactivate_operator_after_precheck):
                rejected = client.post(url, fields)
            self.assertContains(rejected, 'OPERATOR_REQUIRED', status_code=400)
            self.assert_operator_reselection(rejected)
            retry = self.hidden_fields(rejected)
            self.assertEqual(without_csrf(retry), {key: value for key, value in without_csrf(fields).items()
                                                 if key != 'operator_id'})
            self.assertEqual(self.state(), before)
            retry['operator_id'] = str(self.repair_operator.pk)
            renewed = client.post(url, retry)
            self.assertEqual(renewed.status_code, 303)
            self.assertEqual(renewed['Location'], reverse('request-receipt', args=[fields['request_id']]))
            self.assertEqual(client.post(url, retry)['Location'], renewed['Location'])
        self.assertEqual((Operation.objects.count(), RequestReceipt.objects.count()), (1, 1))
        self.assertEqual(Operation.objects.get().operator_id, self.repair_operator.pk)
        self.loan.refresh_from_db()
        self.assertEqual((self.loan.due_on, self.loan.renew_count), (date(2026, 12, 18), 1))

    @staticmethod
    def hidden_fields(response):
        parser = FormParser()
        parser.feed(response.content.decode())
        return parser.forms[0]['hidden']


def without_csrf(fields):
    return {key: value for key, value in fields.items() if key != 'csrfmiddlewaretoken'}


class OperatorOptionsParser(FormParser):
    def __init__(self):
        super().__init__()
        self.in_operator_select = False
        self.options = []

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        attrs = dict(attrs)
        if tag == 'select':
            self.in_operator_select = attrs.get('name') == 'operator_id'
        elif tag == 'option' and self.in_operator_select:
            self.options.append(attrs)

    def handle_endtag(self, tag):
        super().handle_endtag(tag)
        if tag == 'select':
            self.in_operator_select = False
