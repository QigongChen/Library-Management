from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4
import json
import os
import subprocess
import sys
import tempfile

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import connections
from django.test import Client, SimpleTestCase, TransactionTestCase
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


class LostPageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.submit_buttons = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'a' and 'href' in attrs:
            self.links.append(attrs['href'])
        if tag == 'button' and attrs.get('type') == 'submit':
            self.submit_buttons.append(attrs)


class LostTests(TransactionTestCase):
    databases = {'default', 'read'}
    instant = datetime(2026, 12, 11, 16, 1, 2, tzinfo=timezone.utc)

    def setUp(self):
        self.account = get_user_model().objects.create_user('lost-shared')
        self.operator = Operator.objects.create(name='遗失管理员', student_no='007')
        self.other_operator = Operator.objects.create(name='候补管理员', student_no='008')
        self.copy = BookCopy.objects.create(copy_code='007', title='模拟遗失图书', author='作者')
        self.student = Student.objects.create(class_name='一班', student_no='007', name='模拟学生')
        self.loan = Loan.objects.create(copy=self.copy, student=self.student,
            borrowed_on=date(2026, 11, 20), due_on=date(2026, 12, 11), renew_count=1)
        self.lk, self.ck, self.sk = f'LOAN:{self.loan.pk}', f'COPY:{self.copy.pk}', f'STUDENT:{self.student.pk}'
        self.payload = {'loan_id': self.loan.pk}
        self.context = OperatorContext(self.account, self.operator.pk, str(uuid4()), self.versions())
        self.url = reverse('loan-lost', args=[self.loan.pk])

    def versions(self):
        for resource in (self.loan, self.copy, self.student):
            resource.refresh_from_db()
        return {self.lk: self.loan.version, self.ck: self.copy.version, self.sk: self.student.version}

    def state(self):
        return tuple(list(model.objects.order_by('pk').values()) for model in (
            Loan, BookCopy, Student, Operation, OperationResource, RequestReceipt))

    def reject(self, code, *, payload=None, context=None, command='MARK_LOST'):
        before = self.state()
        with self.assertRaises(DomainError) as rejected:
            execute(command, self.payload if payload is None else payload, context or self.context)
        self.assertEqual(rejected.exception.code, code)
        self.assertEqual(self.state(), before)

    @staticmethod
    def fields(response):
        parser = FormParser()
        parser.feed(response.content.decode())
        return parser.forms[0]['hidden']

    def test_lost_preserves_loan_releases_one_slot_and_records_exact_audit(self):
        other = BookCopy.objects.create(copy_code='008', title='另一册', author='作者')
        Loan.objects.create(copy=other, student=self.student, borrowed_on=date(2026, 12, 1), due_on=date(2026, 12, 20))
        with patch('library_core.queries.server_now', return_value=self.instant):
            confirmed = query('mark_lost_form', self.payload, self.account)
            self.assertEqual(set(confirmed), {'as_of', 'today', 'loan_id', 'status', 'borrowed_on', 'due_on',
                'copy', 'student', 'versions', 'can_mark_lost', 'mark_lost_block_code', 'mark_lost_eligibility_message'})
            self.assertEqual((confirmed['as_of'], confirmed['today']), (self.instant.isoformat(), '2026-12-12'))
            self.assertTrue(confirmed['can_mark_lost'])
            self.assertEqual(confirmed['versions'], self.context.expected_versions)
            self.assertEqual((confirmed['student']['active_loan_count'], confirmed['student']['has_overdue']), (2, True))
            with patch('library_core.commands.server_now', return_value=self.instant) as clock:
                result = execute('MARK_LOST', self.payload, self.context)
                clock.assert_called_once_with()
            student = query('students', {}, self.account)['items'][0]
            self.assertEqual((student['active_loan_count'], student['has_overdue']), (1, False))
            self.assertIsNone(student['borrow_block_code'])
            listing = query('copies', {}, self.account)
            self.assertEqual(listing['total'], 2)
            copy = next(item for item in listing['items'] if item['copy_id'] == self.copy.pk)
            self.assertEqual((copy['condition'], copy['is_available'], copy['current_loan_id'], copy['unavailable_reasons']),
                             ('LOST', False, None, ['LOST']))
            record = query('loans', {'status': 'LOST'}, self.account)['items'][0]
            self.assertEqual((record['student_no'], record['copy_code'], record['title']), ('007', '007', '模拟遗失图书'))
            self.assertEqual((record['is_overdue'], record['overdue_days'], record['can_mark_lost'], record['can_return']),
                             (False, 0, False, False))
            self.assertEqual(record['ended_at'], self.instant.isoformat())
        self.assertEqual(self.versions(), {self.lk: 2, self.ck: 2, self.sk: 2})
        self.assertEqual((self.loan.status, self.copy.condition, self.loan.ended_at), ('LOST', 'LOST', self.instant))
        self.assertEqual((self.loan.student_id, self.loan.borrowed_on, self.loan.due_on, self.loan.renew_count),
                         (self.student.pk, date(2026, 11, 20), date(2026, 12, 11), 1))
        self.assertIsNone(self.loan.return_condition)
        self.assertIsNone(self.loan.damage_note)
        self.assertEqual(result['versions'], self.versions())
        self.assertEqual(result['affected_ids'], {'copy_ids': [self.copy.pk], 'student_ids': [self.student.pk], 'loan_ids': [self.loan.pk]})
        operation = Operation.objects.get()
        self.assertEqual((operation.kind, operation.account_id, operation.operator_id, operation.operator_name,
                          operation.operator_student_no, operation.occurred_at),
                         ('MARK_LOST', self.account.pk, self.operator.pk, '遗失管理员', '007', self.instant))
        self.assertEqual(loads_object(operation.input), self.payload)
        self.assertEqual(loads_object(operation.before_fields), {self.lk: {'status': 'ACTIVE', 'ended_at': None}, self.ck: {'condition': 'GOOD'}})
        self.assertEqual(loads_object(operation.after_fields), {self.lk: {'status': 'LOST', 'ended_at': self.instant.isoformat()}, self.ck: {'condition': 'LOST'}})
        self.assertEqual(set(operation.resources.values_list('resource_type', 'resource_id')), {('COPY', self.copy.pk), ('STUDENT', self.student.pk)})
        before = self.state()
        self.assertEqual(execute('MARK_LOST', self.payload, self.context), result)
        self.assertEqual(query('request_receipt', {'request_id': self.context.request_id}, self.account)['result'], result)
        self.assertEqual(self.state(), before)
        self.reject('IDEMPOTENCY_CONFLICT', payload={'loan_id': self.loan.pk + 1})
        self.reject('IDEMPOTENCY_CONFLICT', context=replace(self.context, operator_id=self.other_operator.pk))
        self.reject('COPY_UNAVAILABLE', command='REPAIR', payload={'copy_id': self.copy.pk},
                    context=replace(self.context, request_id=str(uuid4()), expected_versions={self.ck: 2}))
        borrow_context = replace(self.context, request_id=str(uuid4()), expected_versions={self.ck: 2, self.sk: 2})
        self.reject('COPY_UNAVAILABLE', command='BORROW',
                    payload={'copy_id': self.copy.pk, 'student_id': self.student.pk}, context=borrow_context)
        spare = BookCopy.objects.create(copy_code='009', title='可借新册', author='作者')
        with patch('library_core.commands.server_now', return_value=self.instant):
            borrowed = execute('BORROW', {'copy_id': spare.pk, 'student_id': self.student.pk},
                replace(borrow_context, request_id=str(uuid4()), expected_versions={f'COPY:{spare.pk}': 1, self.sk: 2}))
        self.assertEqual(Loan.objects.filter(student=self.student, status='ACTIVE').count(), 2)
        self.assertEqual(Loan.objects.get(pk=borrowed['affected_ids']['loan_ids'][0]).copy_id, spare.pk)
        self.copy.refresh_from_db()
        self.assertEqual(self.copy.condition, 'LOST')

    def test_format_identity_resource_version_and_domain_priority_are_atomic(self):
        for payload in ({}, {'loan_id': True}, {'loan_id': '1'}, {'loan_id': 0}, {'loan_id': 2**63}, dict(self.payload, ended_at='2020')):
            self.reject('INVALID_INPUT', payload=payload)
        self.reject('AUTH_REQUIRED', context=replace(self.context, account=AnonymousUser()))
        self.reject('OPERATOR_REQUIRED', context=replace(self.context, operator_id=None))
        self.reject('INVALID_INPUT', context=replace(self.context, expected_versions={self.lk: 1}))
        for key in (self.lk, self.ck, self.sk):
            self.reject('STALE_VERSION', context=replace(self.context, expected_versions=dict(self.versions(), **{key: 2})))
        BookCopy.objects.filter(pk=self.copy.pk).update(condition='LOST')
        self.reject('COPY_UNAVAILABLE')
        Loan.objects.filter(pk=self.loan.pk).update(status='VOIDED')
        self.reject('STALE_VERSION', context=replace(self.context, expected_versions={self.lk: 2, self.ck: 1, self.sk: 1}))
        self.reject('ALREADY_ENDED')
        for model, resource in ((Student, self.student), (BookCopy, self.copy)):
            model.objects.filter(pk=resource.pk).update(is_effective=False)
            self.reject('NOT_FOUND')
            with self.assertRaises(DomainError) as error:
                query('mark_lost_form', self.payload, self.account)
            self.assertEqual(error.exception.code, 'NOT_FOUND')
            model.objects.filter(pk=resource.pk).update(is_effective=True)
        self.reject('NOT_FOUND', payload={'loan_id': self.loan.pk + 1})

    def test_receipt_failure_rolls_back_full_state_then_same_id_succeeds(self):
        original = RequestReceipt.save
        def fail(receipt, *args, **kwargs):
            original(receipt, *args, **kwargs)
            raise RuntimeError('injected after receipt write')
        with patch.object(RequestReceipt, 'save', fail), self.assertLogs('library_core.commands', 'ERROR'):
            self.reject('INTERNAL_ERROR')
        execute('MARK_LOST', self.payload, self.context)
        self.assertEqual((Operation.objects.count(), OperationResource.objects.count(), RequestReceipt.objects.count()), (1, 2, 1))

    def race_lost_with(self, command):
        self.assertTrue(Path(connections['default'].settings_dict['NAME']).is_file())
        self.assertEqual(connections['default'].settings_dict['NAME'], connections['read'].settings_dict['NAME'])
        barrier = Barrier(2, timeout=5)
        def submit(command, payload, context):
            connection = connections['default']
            connection.ensure_connection()
            identifier = id(connection.connection)
            try:
                barrier.wait()
                return identifier, execute(command, payload, context)
            except DomainError as error:
                return identifier, error.code
            finally:
                connections.close_all()
        second_payload = dict(self.payload, return_condition='GOOD', damage_note='') if command == 'RETURN' else self.payload
        inputs = [('MARK_LOST', self.payload, self.context),
                  (command, second_payload, replace(self.context, request_id=str(uuid4())))]
        original_due, original_count = self.loan.due_on, self.loan.renew_count
        with patch('library_core.commands.server_now', return_value=self.instant), ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(submit, *args) for args in inputs]
            outcomes = [future.result(timeout=12) for future in futures]
        self.assertEqual(len({identifier for identifier, _ in outcomes}), 2)
        self.assertEqual(sum(isinstance(value, dict) for _, value in outcomes), 1)
        self.assertIn('STALE_VERSION', [value for _, value in outcomes])
        self.assertEqual(self.versions(), {self.lk: 2, self.ck: 2, self.sk: 2})
        winner = next(index for index, (_, value) in enumerate(outcomes) if isinstance(value, dict))
        winner_command = inputs[winner][0]
        if winner_command == 'RENEW':
            self.assertEqual((self.loan.status, self.copy.condition, self.loan.ended_at), ('ACTIVE', 'GOOD', None))
            self.assertEqual((self.loan.due_on - original_due).days, 7)
            self.assertEqual(self.loan.renew_count, 1)
        else:
            self.assertEqual((self.loan.status, self.copy.condition),
                             ('LOST', 'LOST') if winner_command == 'MARK_LOST' else ('RETURNED', 'GOOD'))
            self.assertEqual(self.loan.ended_at, self.instant)
            self.assertEqual((self.loan.due_on, self.loan.renew_count), (original_due, original_count))
        self.assertEqual(self.loan.borrowed_on, date(2026, 11, 20))
        self.assertEqual(Operation.objects.get().kind, winner_command)
        self.assertEqual((Operation.objects.count(), OperationResource.objects.count(), RequestReceipt.objects.count()), (1, 2, 1))
        print(f'MARK_LOST_{command}_RACE ' + json.dumps({'clock': self.instant.isoformat(), 'commands': [item[0] for item in inputs],
            'inputs': [item[1] for item in inputs], 'versions': dict(self.context.expected_versions),
            'request_ids': [item[2].request_id for item in inputs],
            'responses': [value for _, value in outcomes], 'final_state': [self.loan.status, self.copy.condition],
            'final_due_on': self.loan.due_on.isoformat(), 'final_renew_count': self.loan.renew_count,
            'final_ended_at': self.loan.ended_at.isoformat() if self.loan.ended_at else None,
            'final_versions': self.versions()}, ensure_ascii=False))

    def test_two_file_connections_race_lost_and_return_exactly_one_end(self):
        self.race_lost_with('RETURN')

    def test_two_file_connections_race_lost_and_renew_exactly_one_mutation(self):
        Loan.objects.filter(pk=self.loan.pk).update(due_on=date(2026, 12, 12), renew_count=0)
        self.versions()
        self.race_lost_with('RENEW')

    def test_two_file_connections_race_distinct_lost_requests_exactly_one_end(self):
        self.race_lost_with('MARK_LOST')

    def test_midnight_due_day_and_next_day_lost_display_boundary(self):
        self.client.force_login(self.account)
        instants = [(datetime(2026, 12, 11, 15, 59, 59, tzinfo=timezone.utc), '2026-12-11 23:59:59', False),
                    (datetime(2026, 12, 11, 16, 0, 0, tzinfo=timezone.utc), '2026-12-12 00:00:00', True)]
        for index, (instant, display, overdue) in enumerate(instants):
            with self.subTest(instant=instant):
                copy = self.copy if index == 0 else BookCopy.objects.create(copy_code='midnight', title='午夜模拟册', author='作者')
                loan = self.loan if index == 0 else Loan.objects.create(copy=copy, student=self.student,
                    borrowed_on=date(2026, 11, 20), due_on=date(2026, 12, 11))
                with patch('library_core.queries.server_now', return_value=instant), patch('library_core.commands.server_now', return_value=instant):
                    filters = {'copy_id': copy.pk}
                    active = query('loans', filters, self.account)['items'][0]
                    self.assertEqual((active['is_overdue'], active['overdue_days']), (overdue, int(overdue)))
                    url = reverse('loan-lost', args=[loan.pk])
                    fields = dict(self.fields(self.client.get(url)), operator_id=str(self.operator.pk))
                    self.assertEqual(self.client.post(url, fields).status_code, 303)
                    record = query('loans', filters, self.account)['items'][0]
                    self.assertEqual((record['status'], record['ended_at'], record['is_overdue'], record['overdue_days']),
                                     ('LOST', instant.isoformat(), False, 0))
                    page = self.client.get(reverse('loan-records'), filters)
                    self.assertContains(page, f'遗失时间 {display}（北京时间）')
                    if overdue:
                        self.assertContains(page, '遗失登记前曾逾期')
                    else:
                        self.assertNotContains(page, '遗失登记前曾逾期')

    def test_other_overdue_loan_still_blocks_real_borrow_and_renew_after_lost(self):
        other = BookCopy.objects.create(copy_code='overdue', title='另一逾期册', author='作者')
        other_loan = Loan.objects.create(copy=other, student=self.student,
            borrowed_on=date(2026, 11, 20), due_on=date(2026, 12, 10))
        spare = BookCopy.objects.create(copy_code='spare', title='可借册', author='作者')
        with patch('library_core.commands.server_now', return_value=self.instant), patch('library_core.queries.server_now', return_value=self.instant):
            execute('MARK_LOST', self.payload, self.context)
            student = query('students', {}, self.account)['items'][0]
            self.assertEqual((student['active_loan_count'], student['has_overdue'], student['borrow_block_code']),
                             (1, True, 'OVERDUE_BLOCKED'))
            self.assertEqual(student['overdue_due_dates'], ['2026-12-10'])
            self.reject('OVERDUE_BLOCKED', command='BORROW', payload={'copy_id': spare.pk, 'student_id': self.student.pk},
                context=replace(self.context, request_id=str(uuid4()), expected_versions={f'COPY:{spare.pk}': 1, self.sk: 2}))
            self.reject('OVERDUE_BLOCKED', command='RENEW', payload={'loan_id': other_loan.pk},
                context=replace(self.context, request_id=str(uuid4()), expected_versions={f'COPY:{other.pk}': 1, self.sk: 2, f'LOAN:{other_loan.pk}': 1}))

    def test_committed_post_with_response_failure_recovers_original_receipt_and_post(self):
        client = Client(enforce_csrf_checks=True, raise_request_exception=False)
        client.force_login(self.account)
        fields = dict(self.fields(client.get(self.url)), operator_id=str(self.operator.pk))
        with patch('loans.views.receipt_redirect', side_effect=RuntimeError('injected response failure after commit')):
            failed = client.post(self.url, fields)
        self.assertEqual(failed.status_code, 500)
        committed = self.state()
        self.assertEqual(self.versions(), {self.lk: 2, self.ck: 2, self.sk: 2})
        receipt_url = reverse('request-receipt', args=[fields['request_id']])
        self.assertContains(client.get(receipt_url), '遗失登记成功')
        retry = client.post(self.url, fields)
        self.assertEqual((retry.status_code, retry['Location']), (303, receipt_url))
        self.assertEqual(self.state(), committed)
        self.assertEqual((Operation.objects.count(), RequestReceipt.objects.count()), (1, 1))

    def test_real_csrf_form_operator_recovery_receipt_listing_and_logout(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.account)
        with patch('library_core.queries.server_now', return_value=self.instant):
            listing = client.get(reverse('loan-records'), {'copy_id': self.copy.pk})
            item = listing.context['listing']['items'][0]
            self.assertEqual(item['loan_id'], self.loan.pk)
            self.assertTrue(item['can_mark_lost'])
            links = LostPageParser()
            links.feed(listing.content.decode())
            self.assertIn(self.url, links.links)
            page = client.get(next(link for link in links.links if link == self.url))
        self.assertContains(page, '2026-12-12 00:01:02（北京时间）')
        self.assertContains(page, '确认登记遗失并结束借阅')
        buttons = LostPageParser()
        buttons.feed(page.content.decode())
        self.assertEqual(len(buttons.submit_buttons), 1)
        self.assertNotIn('disabled', buttons.submit_buttons[0])
        fields = self.fields(page)
        self.assertNotIn('operator_id', fields)
        before = self.state()
        self.assertEqual(client.post(self.url, dict(fields, csrfmiddlewaretoken='invalid')).status_code, 403)
        missing = client.post(self.url, fields)
        self.assertContains(missing, 'OPERATOR_REQUIRED', status_code=400)
        recovered = self.fields(missing)
        for key in ('request_id', 'expected_versions', 'loan_id'):
            self.assertEqual(recovered[key], fields[key])
        recovered['operator_id'] = str(self.operator.pk)
        for modified in (dict(recovered, loan_id=str(self.loan.pk + 1)), dict(recovered, loan_id='１'),
                         dict(recovered, loan_id=[fields['loan_id']] * 2), dict(recovered, status='LOST')):
            self.assertEqual(client.post(self.url, modified).status_code, 400)
            self.assertEqual(self.state(), before)
        for suffix in ('?loan_id=1', '?x=1&x=1'):
            self.assertEqual(client.get(self.url + suffix).status_code, 400)
        with patch('loans.views.execute', side_effect=DomainError('BUSY', '忙', status=503, retryable=True)):
            busy = client.post(self.url, recovered)
        retry = self.fields(busy)
        self.assertEqual({k: v for k, v in retry.items() if k != 'csrfmiddlewaretoken'},
                         {k: v for k, v in recovered.items() if k != 'csrfmiddlewaretoken'})
        with patch('library_core.commands.server_now', return_value=self.instant):
            result = client.post(self.url, retry)
        self.assertEqual(result.status_code, 303)
        self.assertEqual(result['Location'], reverse('request-receipt', args=[fields['request_id']]))
        self.assertEqual(client.post(self.url, retry)['Location'], result['Location'])
        self.assertContains(client.get(result['Location']), '遗失登记成功')
        records = client.get(reverse('loan-records'))
        self.assertContains(records, '遗失时间 2026-12-12 00:01:02（北京时间）')
        self.assertContains(records, '遗失登记前曾逾期')
        self.assertNotContains(records, '归还时间')
        self.assertNotContains(records, '查看并确认遗失')
        self.assertContains(client.get(self.url), 'disabled')
        client.post('/logout', {'csrfmiddlewaretoken': client.cookies['csrftoken'].value})
        for url in (self.url, reverse('loan-records'), result['Location']):
            self.assertEqual(client.get(url).status_code, 302)
        self.assertEqual(client.post(self.url, retry).status_code, 302)

    def test_operator_deactivated_after_precheck_can_be_reselected_with_original_id(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.account)
        fields = dict(self.fields(client.get(self.url)), operator_id=str(self.operator.pk))
        before = self.state()
        def deactivate(*args, **kwargs):
            context = build_operator_context(*args, **kwargs)
            Operator.objects.filter(pk=self.operator.pk).update(active=False)
            return context
        with patch('loans.views.build_operator_context', side_effect=deactivate):
            response = client.post(self.url, fields)
        self.assertContains(response, 'OPERATOR_REQUIRED', status_code=400)
        self.assertEqual(self.state(), before)
        retry = self.fields(response)
        self.assertNotIn('operator_id', retry)
        for key in ('request_id', 'loan_id', 'expected_versions'):
            self.assertEqual(retry[key], fields[key])
        retry['operator_id'] = str(self.other_operator.pk)
        self.assertEqual(client.post(self.url, retry).status_code, 303)
        self.assertEqual(Operation.objects.get().operator_id, self.other_operator.pk)


class LostProcessRestartTests(SimpleTestCase):
    def test_new_process_replays_original_receipt_without_second_mutation(self):
        with tempfile.TemporaryDirectory(prefix='lost-restart-') as directory:
            env = dict(os.environ, LIBRARY_DATABASE_PATH=str(Path(directory) / 'lost.sqlite3'), PYTHONIOENCODING='utf-8')
            subprocess.run([sys.executable, str(settings.BASE_DIR / 'manage.py'), 'migrate', '--noinput'],
                           cwd=settings.BASE_DIR, env=env, check=True, capture_output=True, timeout=60)
            setup = """
import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()
from django.contrib.auth import get_user_model
from accounts.models import Operator
from accounts.operator_context import OperatorContext
from catalog.models import BookCopy
from students.models import Student
from loans.models import Loan
from library_core.commands import execute
from library_core.models import Operation, RequestReceipt
from library_core.queries import query
from datetime import date
import json
"""
            first = setup + """
account = get_user_model().objects.create_user('restart-lost')
operator = Operator.objects.create(name='模拟遗失管理员', student_no='007')
copy = BookCopy.objects.create(copy_code='007', title='模拟遗失', author='作者')
student = Student.objects.create(class_name='一班', student_no='007', name='模拟学生')
loan = Loan.objects.create(copy=copy, student=student, borrowed_on=date(2026,12,1), due_on=date(2026,12,15))
context = OperatorContext(account, operator.pk, '066555af-900a-4a55-b990-b6cc781b9889', {'LOAN:1':1,'COPY:1':1,'STUDENT:1':1})
print(json.dumps(execute('MARK_LOST', {'loan_id':1}, context), ensure_ascii=False))
"""
            second = setup + """
context = OperatorContext(get_user_model().objects.get(), Operator.objects.get().pk, '066555af-900a-4a55-b990-b6cc781b9889', {'LOAN:1':1,'COPY:1':1,'STUDENT:1':1})
result = execute('MARK_LOST', {'loan_id':1}, context)
if query('request_receipt', {'request_id':context.request_id}, context.account)['result'] != result:
    raise RuntimeError('Restart receipt mismatch')
if (Loan.objects.get().status, BookCopy.objects.get().condition) != ('LOST','LOST'):
    raise RuntimeError('Restart lost state mismatch')
if [Loan.objects.get().version, BookCopy.objects.get().version, Student.objects.get().version] != [2,2,2]:
    raise RuntimeError('Restart versions mismatch')
if Operation.objects.count() != 1 or RequestReceipt.objects.count() != 1:
    raise RuntimeError('Restart duplicate operation or receipt')
print(json.dumps(result, ensure_ascii=False))
"""
            results = [subprocess.run([sys.executable, '-c', script], cwd=settings.BASE_DIR, env=env,
                       check=True, capture_output=True, timeout=30).stdout for script in (first, second)]
            self.assertEqual(json.loads(results[0]), json.loads(results[1]))
