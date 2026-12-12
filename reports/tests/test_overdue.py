from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from threading import Event, Thread
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4
import json
import sqlite3

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.models import Session
from django.db import connections
from django.db.models.query import QuerySet
from django.test import Client, TransactionTestCase
from django.urls import reverse
from django.utils import timezone as django_timezone

from accounts.models import Operator
from accounts.operator_context import OperatorContext
from catalog.models import BookCopy
from library_core.commands import execute
from library_core.errors import DomainError
from library_core.models import Operation, OperationResource, RequestReceipt
from library_core.queries import query
from loans.models import Loan
from students.models import Student


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'a' and 'href' in attrs:
            self.links.append(attrs['href'])


class OverdueTests(TransactionTestCase):
    databases = {'default', 'read'}
    instant = datetime(2026, 12, 15, 16, tzinfo=timezone.utc)

    def setUp(self):
        self.account = get_user_model().objects.create_user('overdue-shared')
        self.operator = Operator.objects.create(name='模拟管理员', student_no='007')
        self.student = Student.objects.create(class_name='一班', student_no='007', name='林同学')
        self.url = reverse('overdue')

    def loan(self, *, student=None, due=date(2026, 12, 15), status='ACTIVE',
             condition='GOOD', copy_code=None, title='星空', pk=None, renew_count=0):
        copy = BookCopy.objects.create(copy_code=copy_code or str(uuid4()), title=title,
                                       author='模拟作者', condition=condition)
        fields = {'copy': copy, 'student': student or self.student, 'borrowed_on': date(2026, 12, 1),
                  'due_on': due, 'status': status, 'renew_count': renew_count}
        if pk is not None:
            fields['pk'] = pk
        if status in ('RETURNED', 'LOST'):
            fields['ended_at'] = self.instant
        if status == 'RETURNED':
            fields.update(return_condition=condition, damage_note='破损' if condition == 'DAMAGED' else None)
        return Loan.objects.create(**fields)

    def result(self, filters=None):
        with patch('library_core.queries.server_now', return_value=self.instant):
            return query('overdue', filters or {}, self.account)

    def state(self):
        return tuple(list(model.objects.order_by('pk').values()) for model in
                     (Loan, BookCopy, Student, Operation, OperationResource, RequestReceipt))

    def context(self, loan):
        loan.refresh_from_db()
        loan.copy.refresh_from_db()
        loan.student.refresh_from_db()
        return OperatorContext(self.account, self.operator.pk, str(uuid4()), {
            f'LOAN:{loan.pk}': loan.version, f'COPY:{loan.copy_id}': loan.copy.version,
            f'STUDENT:{loan.student_id}': loan.student.version})

    def test_beijing_midnight_and_client_timezones_use_one_server_instant(self):
        loan = self.loan(copy_code='001')
        before = self.state()
        for instant, expected in ((datetime(2026, 12, 15, 15, 59, tzinfo=timezone.utc), 0), (self.instant, 1)):
            for hours in (-12, 14):
                with self.subTest(instant=instant, timezone=hours), django_timezone.override(timezone(timedelta(hours=hours))), \
                        patch('library_core.queries.server_now', return_value=instant) as clock:
                    result = query('overdue', {}, self.account)
                    clock.assert_called_once_with()
                self.assertEqual(result['as_of'], instant.isoformat())
                self.assertEqual(result['today'], '2026-12-16' if expected else '2026-12-15')
                self.assertEqual(result['total'], expected)
                if expected:
                    self.assertEqual(result['items'], [{'loan_id': loan.pk, 'copy_id': loan.copy_id,
                        'copy_code': '001', 'title': '星空', 'student_id': self.student.pk,
                        'class_name': '一班', 'student_no': '007', 'name': '林同学',
                        'due_on': '2026-12-15', 'overdue_days': 1}])
                else:
                    self.assertEqual(result['items'], [])
        self.assertEqual(self.state(), before)
        print('OVERDUE_BOUNDARY ' + json.dumps({'due_on': '2026-12-15',
            'beijing_2359_total': 0, 'beijing_0000_total': 1, 'overdue_days': 1,
            'client_timezone_offsets': [-12, 14]}, ensure_ascii=False))

    def test_due_date_id_order_same_name_and_two_loans_remain_separate(self):
        self.loan(pk=9, due=date(2026, 12, 14), copy_code='009')
        self.loan(pk=4, due=date(2026, 12, 14), copy_code='004')
        other = Student.objects.create(class_name='二班', student_no='007', name='林同学')
        self.loan(pk=2, student=other, copy_code='002')
        result = self.result()
        self.assertEqual([row['loan_id'] for row in result['items']], [4, 9, 2])
        self.assertEqual([row['overdue_days'] for row in result['items']], [2, 2, 1])
        selected = self.result({'class_name': ' 一班 ', 'student_no': '007', 'name': '林', 'title': '星'})
        self.assertEqual([row['loan_id'] for row in selected['items']], [4, 9])
        self.assertEqual(self.result({'student_no': '7'})['items'], [])
        self.assertEqual(self.result({'copy_code': '004'})['items'][0]['loan_id'], 4)
        self.assertEqual(self.result({'copy_code': '04'})['items'], [])
        self.client.force_login(self.account)
        with patch('library_core.queries.server_now', return_value=self.instant):
            page = self.client.get(self.url)
        content = page.content.decode()
        for identifier, class_name, copy_code, days in ((4, '一班', '004', 2), (9, '一班', '009', 2), (2, '二班', '002', 1)):
            self.assertContains(page, f'<tr><td>{identifier}</td><td>{class_name}</td><td>007</td>'
                f'<td>林同学</td><td>星空</td><td>{copy_code}</td>'
                f'<td>2026-12-{14 if days == 2 else 15}</td><td>{days} 天</td></tr>', html=True)
        positions = [content.index(f'<tr><td>{identifier}</td>') for identifier in (4, 9, 2)]
        self.assertEqual(positions, sorted(positions))

    def test_real_returns_and_loss_voided_and_ineffective_resources_are_excluded(self):
        with patch('library_core.commands.server_now', return_value=self.instant):
            for condition in ('GOOD', 'DAMAGED'):
                loan = self.loan()
                execute('RETURN', {'loan_id': loan.pk, 'return_condition': condition,
                                  'damage_note': '书角破损' if condition == 'DAMAGED' else ''}, self.context(loan))
            lost = self.loan()
            execute('MARK_LOST', {'loan_id': lost.pk}, self.context(lost))
        self.loan(status='VOIDED')
        active = self.loan()
        bad_copy = self.loan()
        BookCopy.objects.filter(pk=bad_copy.copy_id).update(is_effective=False)
        inactive = Student.objects.create(class_name='三班', student_no='001', name='停用模拟', is_effective=False)
        self.loan(student=inactive)
        before = self.state()
        result = self.result()
        self.assertEqual((result['total'], [row['loan_id'] for row in result['items']]), (1, [active.pk]))
        self.assertEqual(self.state(), before)

    def test_restored_state_fixtures_reappear_and_renewed_future_due_is_excluded(self):
        restored = []
        for index, previous in enumerate(('RETURNED', 'LOST', 'ACTIVE')):
            student = Student.objects.create(class_name='恢复夹具', student_no=str(index), name='模拟学生')
            loan = self.loan(student=student, status=previous,
                             condition='LOST' if previous == 'LOST' else 'GOOD',
                             due=date(2026, 12, 22) if previous == 'ACTIVE' else date(2026, 12, 15),
                             renew_count=1 if previous == 'ACTIVE' else 0)
            # Post-undo state fixtures; the real UNDO command belongs to Epic 3.
            Loan.objects.filter(pk=loan.pk).update(status='ACTIVE', ended_at=None,
                return_condition=None, damage_note=None, due_on=date(2026, 12, 15), renew_count=0)
            BookCopy.objects.filter(pk=loan.copy_id).update(condition='GOOD')
            restored.append(loan.pk)
        self.loan(due=date(2026, 12, 22), renew_count=1)
        result = self.result()
        self.assertEqual([row['loan_id'] for row in result['items']], restored)
        self.assertEqual([row['overdue_days'] for row in result['items']], [1, 1, 1])

    def create_page(self):
        return [self.loan(student=Student.objects.create(class_name='分页班', student_no=str(100 + index),
                     name='分页模拟同学'), copy_code=f'copy-{index:03}', title='分页星空') for index in range(21)]

    def test_real_renewal_on_due_day_excludes_the_loan_on_the_next_day(self):
        loan = self.loan()
        with patch('library_core.commands.server_now', return_value=datetime(2026, 12, 15, 1, tzinfo=timezone.utc)):
            execute('RENEW', {'loan_id': loan.pk}, self.context(loan))
        loan.refresh_from_db()
        self.assertEqual((loan.due_on, loan.renew_count), (date(2026, 12, 22), 1))
        before = self.state()
        self.assertEqual((self.result()['total'], self.result()['items']), (0, []))
        self.assertEqual(self.state(), before)

    def test_failed_return_and_loss_preserve_the_current_overdue_row(self):
        loan = self.loan()
        baseline, state = self.result(), self.state()
        original = RequestReceipt.save

        def fail_after_receipt(receipt, *args, **kwargs):
            original(receipt, *args, **kwargs)
            raise RuntimeError('injected after receipt write')

        for command, payload in (('RETURN', {'loan_id': loan.pk, 'return_condition': 'GOOD', 'damage_note': ''}),
                                 ('MARK_LOST', {'loan_id': loan.pk})):
            with self.subTest(command=command), patch.object(RequestReceipt, 'save', fail_after_receipt), \
                    self.assertLogs('library_core.commands', 'ERROR'), self.assertRaises(DomainError) as failure:
                execute(command, payload, self.context(loan))
            self.assertEqual(failure.exception.code, 'INTERNAL_ERROR')
            self.assertEqual(self.result(), baseline)
            self.assertEqual(self.state(), state)

    def test_empty_out_of_range_page_keeps_total_and_first_page_filter_link(self):
        self.loan()
        self.client.force_login(self.account)
        with patch('library_core.queries.server_now', return_value=self.instant):
            page = self.client.get(self.url, {'class_name': '一班', 'student_no': '007', 'page': '99'})
            self.assertContains(page, '共 1 笔逾期借阅')
            self.assertContains(page, '本页暂无记录')
            self.assertNotContains(page, '暂无符合条件')
            links = Links()
            links.feed(page.content.decode())
            first = next(link for link in links.links if parse_qs(urlsplit(link).query).get('page') == ['1'])
            self.assertEqual(parse_qs(urlsplit(first).query), {'class_name': ['一班'], 'student_no': ['007'], 'page': ['1']})
            restored = self.client.get(self.url + first)
        self.assertContains(restored, '林同学')
        self.assertNotContains(restored, '本页暂无记录')

    def test_twenty_plus_one_pagination_filters_limits_and_literal_fragments(self):
        loans = self.create_page()
        first, second = self.result(), self.result({'page': '2'})
        self.assertEqual((first['total'], len(first['items']), len(second['items'])), (21, 20, 1))
        self.assertEqual([row['loan_id'] for row in first['items'] + second['items']], [loan.pk for loan in loans])
        self.assertEqual(self.result({'page': 3})['items'], [])
        self.assertEqual(self.result({'page_size': '101'})['page_size'], 100)
        self.assertEqual(self.result({'page': 2147483647})['items'], [])
        self.assertEqual(self.result({'name': '模拟', 'title': '星空', 'class_name': '分页班'})['total'], 21)
        self.assertEqual(self.result({'name': '不匹配'})['total'], 0)
        self.assertEqual(self.result({'copy_code': 'copy-000'})['items'][0]['loan_id'], loans[0].pk)
        self.assertEqual(self.result(dict.fromkeys(('class_name', 'student_no', 'name', 'copy_code', 'title'), '  '))['total'], 21)
        special = self.loan(title='星%_空')
        self.assertEqual([row['loan_id'] for row in self.result({'title': '%_'})['items']], [special.pk])
        long_title = self.loan(title='书' * 200)
        self.assertEqual(self.result({'title': '书' * 200})['items'][0]['loan_id'], long_title.pk)

    def test_invalid_filters_are_rejected_without_business_changes(self):
        self.loan()
        before = self.state()
        invalid_filters = [{'today': '2000-01-01'}, {'status': 'ACTIVE'}, {'class_name': 123}, {'name': '\x00'},
            {'title': '\x00'}, {'title': '星\x00空'}, {'copy_code': '00\x001'},
            {'title': '书' * 201}, {'student_no': '0' * 33}, {'copy_code': '0' * 65}]
        invalid_filters += [{field: value} for field in ('page', 'page_size')
                            for value in (0, -1, True, '１', '1.5', '1' * 11, 2147483648)]
        for filters in invalid_filters:
            with self.subTest(filters=filters), self.assertRaises(DomainError) as rejected:
                self.result(filters)
            self.assertEqual((rejected.exception.code, rejected.exception.status), ('INVALID_INPUT', 400))
            self.assertEqual(self.state(), before)

    def test_home_link_real_filter_form_paging_cache_and_read_only(self):
        self.create_page()
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.account)
        self.assertContains(client.get('/'), f'href="{self.url}"')
        before = self.state()
        filters = {'class_name': '分页班', 'student_no': '', 'name': '模拟', 'copy_code': '', 'title': '星空'}
        with patch('library_core.queries.server_now', return_value=self.instant):
            page = client.get(self.url, filters, HTTP_X_TIMEZONE='America/Los_Angeles')
            self.assertContains(page, '2026-12-16 00:00:00（北京时间）')
            self.assertContains(page, '共 21 笔逾期借阅')
            self.assertContains(page, 'value="分页班"')
            self.assertIn('no-store', page['Cache-Control'])
            links = Links()
            links.feed(page.content.decode())
            next_link = next(link for link in links.links if parse_qs(urlsplit(link).query).get('page') == ['2'])
            params = parse_qs(urlsplit(next_link).query)
            self.assertEqual((params['class_name'], params['name'], params['title']), (['分页班'], ['模拟'], ['星空']))
            next_page = client.get(self.url + next_link)
            self.assertEqual(len(next_page.context['listing']['items']), 1)
            self.assertContains(next_page, '上一页')
            empty = client.get(self.url, {'name': '不匹配'})
            self.assertContains(empty, '暂无符合条件的当前逾期借阅')
            self.assertContains(empty, '共 0 笔逾期借阅')
        self.assertEqual(self.state(), before)
        self.assertNotContains(page, 'operator_id')
        self.assertEqual(Client().post(self.url).status_code, 302)
        client_without_csrf = Client()
        client_without_csrf.force_login(self.account)
        self.assertEqual(client_without_csrf.post(self.url).status_code, 405)
        self.assertEqual(self.state(), before)

    def test_query_errors_and_duplicate_parameters_never_render_business_rows(self):
        self.loan(title='受保护书名')
        self.client.force_login(self.account)
        for filters in ({'page': 'bad'}, {'class_name': ['一班', '二班']}, {'unexpected': 'value'}):
            response = self.client.get(self.url, filters)
            self.assertEqual(response.status_code, 400)
            self.assertNotContains(response, '受保护书名', status_code=400)
        with patch('reports.views.query', side_effect=DomainError('INTERNAL_ERROR', '查询未完成，请重试。', status=500)):
            response = self.client.get(self.url)
        self.assertContains(response, 'INTERNAL_ERROR', status_code=500)
        self.assertNotContains(response, '暂无符合条件', status_code=500)
        self.assertNotContains(response, '受保护书名', status_code=500)

    def test_anonymous_logout_expired_session_and_disabled_account_cannot_read(self):
        self.loan(title='受保护书名')
        self.assertEqual(self.client.get(self.url).status_code, 302)
        with self.assertRaises(DomainError) as rejected:
            query('overdue', {}, AnonymousUser())
        self.assertEqual((rejected.exception.code, rejected.exception.status), ('AUTH_REQUIRED', 401))
        self.client.force_login(self.account)
        self.client.post('/logout')
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.force_login(self.account)
        Session.objects.filter(session_key=self.client.session.session_key).update(expire_date=django_timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.force_login(self.account)
        get_user_model().objects.filter(pk=self.account.pk).update(is_active=False)
        self.assertEqual(self.client.get(self.url).status_code, 302)
        with self.assertRaises(DomainError) as rejected:
            query('overdue', {}, self.account)
        self.assertEqual((rejected.exception.code, rejected.exception.status), ('AUTH_REQUIRED', 401))

    def test_total_and_rows_share_one_read_snapshot_during_independent_commit(self):
        loan = self.loan()
        path = connections['default'].settings_dict['NAME']
        self.assertTrue(Path(path).is_file())
        self.assertEqual(path, connections['read'].settings_dict['NAME'])
        ready, finished = Event(), Event()
        failures, threads = [], []
        original = QuerySet.count

        def writer():
            connection = sqlite3.connect(path, timeout=5)
            try:
                connection.execute('BEGIN IMMEDIATE')
                connection.execute("UPDATE loans_loan SET status='RETURNED',ended_at=?,return_condition='GOOD' WHERE id=?",
                                   ('2026-12-16 00:00:00', loan.pk))
                ready.set()
                connection.commit()
            except Exception as error:
                failures.append(error)
            finally:
                connection.close()
                finished.set()

        def counted(records):
            total = original(records)
            if records.model is Loan and records.db == 'read':
                thread = Thread(target=writer)
                threads.append(thread)
                thread.start()
                self.assertTrue(ready.wait(3))
                self.assertFalse(finished.is_set())
            return total

        with patch.object(QuerySet, 'count', counted):
            old = self.result()
        for thread in threads:
            thread.join(6)
            self.assertFalse(thread.is_alive())
        self.assertFalse(failures)
        self.assertEqual((old['total'], [item['loan_id'] for item in old['items']]), (1, [loan.pk]))
        current = self.result()
        self.assertEqual((current['total'], current['items']), (0, []))
        with self.assertNumQueries(0, using='read'):
            self.assertEqual(json.loads(json.dumps(old))['total'], 1)
        with connections['read'].cursor() as cursor:
            cursor.execute('PRAGMA query_only')
            self.assertEqual(cursor.fetchone()[0], 1)
        print('OVERDUE_READ_SNAPSHOT ' + json.dumps({'before_total': old['total'],
            'before_ids': [loan.pk], 'after_total': current['total'], 'after_ids': [],
            'same_file_independent_writer': True}))
