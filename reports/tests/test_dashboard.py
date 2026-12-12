from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from threading import Event, Thread
from unittest.mock import patch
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

VALUES = ('total_copies', 'available_copies', 'on_loan_copies', 'overdue_loans')
PREFIX = {BookCopy: 'COPY', Student: 'STUDENT', Loan: 'LOAN'}


class DashboardTests(TransactionTestCase):
    databases = {'default', 'read'}
    # 北京时间 2026-12-16 20:00，业务日期 2026-12-16。
    instant = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)

    def setUp(self):
        self.account = get_user_model().objects.create_user('dashboard-shared')
        self.operator = Operator.objects.create(name='模拟管理员', student_no='007')
        self.url = reverse('home')

    # ---------- fixtures ----------

    def copy(self, code, condition='GOOD', effective=True, title=None):
        return BookCopy.objects.create(copy_code=code, title=title or f'模拟{code}',
                                       author='模拟作者', condition=condition, is_effective=effective)

    def student(self, no, name='模拟同学', class_name='一班'):
        return Student.objects.create(class_name=class_name, student_no=no, name=name)

    def loan(self, copy, student, due_on, status='ACTIVE', renew_count=0):
        fields = {'copy': copy, 'student': student, 'borrowed_on': date(2026, 12, 1),
                  'due_on': due_on, 'status': status, 'renew_count': renew_count}
        if status in ('RETURNED', 'LOST'):
            fields['ended_at'] = self.instant
        if status == 'RETURNED':
            fields.update(return_condition=copy.condition,
                          damage_note='破损' if copy.condition == 'DAMAGED' else None)
        return Loan.objects.create(**fields)

    def baseline(self):
        """AC-4.2.2 基准：A、B 完好在架；C 昨日到期；D 今日到期；E 破损；F 遗失；G 建档已撤销。"""
        fixture = {
            'a': self.copy('A'), 'b': self.copy('B'), 'c': self.copy('C'), 'd': self.copy('D'),
            'e': self.copy('E', condition='DAMAGED'), 'f': self.copy('F', condition='LOST'),
            'g': self.copy('G', effective=False),
        }
        fixture['s_c'] = self.student('101', 'C同学')
        fixture['s_d'] = self.student('102', 'D同学')
        fixture['loan_c'] = self.loan(fixture['c'], fixture['s_c'], date(2026, 12, 15))
        fixture['loan_d'] = self.loan(fixture['d'], fixture['s_d'], date(2026, 12, 16))
        return fixture

    # ---------- helpers ----------

    def result(self, filters=None, instant=None):
        with patch('library_core.queries.server_now', return_value=instant or self.instant):
            return query('dashboard', filters or {}, self.account)

    def values(self, filters=None, instant=None):
        summary = self.result(filters, instant)
        return tuple(summary[field] for field in VALUES)

    def state(self):
        return tuple(list(model.objects.order_by('pk').values()) for model in
                     (Loan, BookCopy, Student, Operation, OperationResource, RequestReceipt))

    def versions(self, *records):
        versions = {}
        for record in records:
            record.refresh_from_db()
            versions[f'{PREFIX[type(record)]}:{record.pk}'] = record.version
        return versions

    def context(self, *records):
        return OperatorContext(self.account, self.operator.pk, str(uuid4()), self.versions(*records))

    def run_command(self, command, payload, *records):
        with patch('library_core.commands.server_now', return_value=self.instant):
            return execute(command, payload, self.context(*records))

    # ---------- AC-4.2.1 ----------

    def test_empty_or_fully_undone_inventory_reports_zero_with_clock(self):
        before = self.state()
        empty = self.result()
        self.assertEqual(set(empty), {'as_of', 'today', *VALUES})
        self.assertEqual(tuple(empty[field] for field in VALUES), (0, 0, 0, 0))
        self.assertEqual(empty['today'], '2026-12-16')
        self.assertEqual(datetime.fromisoformat(empty['as_of']), self.instant)
        self.assertNotIn('items', empty)

        for code in ('A', 'B'):
            self.copy(code, effective=False)
        undone = self.copy('C', effective=False)
        self.student('101')
        Loan.objects.create(copy=undone, student=Student.objects.get(), borrowed_on=date(2026, 12, 1),
                            due_on=date(2026, 12, 10), status='VOIDED')
        self.assertEqual(self.values(), (0, 0, 0, 0))
        self.assertEqual((Operation.objects.count(), RequestReceipt.objects.count()), (0, 0))
        self.assertEqual(before[-2:], (list(Operation.objects.values()), list(RequestReceipt.objects.values())))

        self.client.force_login(self.account)
        with patch('library_core.queries.server_now', return_value=self.instant):
            page = self.client.get(self.url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, '总册数')
        self.assertContains(page, '当前逾期笔数')
        self.assertContains(page, '业务日期 2026-12-16')
        for forbidden in ('排名', '评价', '联系方式', 'C同学'):
            self.assertNotContains(page, forbidden)

    # ---------- AC-4.2.2 ----------

    def test_baseline_quadruple_matches_detail_and_excludes_undone_copy(self):
        fixture = self.baseline()
        summary = self.result()
        self.assertEqual(tuple(summary[field] for field in VALUES), (6, 2, 2, 1))

        detail = list(BookCopy.objects.using('read').filter(is_effective=True).values_list('pk', flat=True))
        self.assertEqual(summary['total_copies'], len(detail))
        self.assertNotIn(fixture['g'].pk, detail)
        self.assertEqual(query('copies', {}, self.account)['total'], summary['total_copies'])
        self.assertEqual(summary['available_copies'], 2)
        self.assertEqual(sorted(Loan.objects.using('read').filter(status='ACTIVE')
                                .values_list('copy__copy_code', flat=True)), ['C', 'D'])
        self.assertEqual(summary['on_loan_copies'], 2)
        self.assertEqual(list(Loan.objects.using('read').filter(
            status='ACTIVE', due_on__lt=date(2026, 12, 16)).values_list('copy__copy_code', flat=True)), ['C'])
        self.assertEqual(summary['overdue_loans'], 1)

        self.client.force_login(self.account)
        with patch('library_core.queries.server_now', return_value=self.instant):
            page = self.client.get(self.url)
        self.assertEqual(tuple(page.context['summary'][field] for field in VALUES), (6, 2, 2, 1))
        self.assertContains(page, '2026-12-16 20:00:00（北京时间）')
        self.assertIn('no-store', page['Cache-Control'])
        self.assertNotContains(page, 'C同学')
        self.assertNotContains(page, '模拟C')
        self.assertEqual(Client().get(self.url).status_code, 302)
        self.assertEqual(Client().post(self.url).status_code, 302)

    # ---------- AC-4.2.3 ----------

    def borrow_a_new_student(self, fixture):
        """借 A 的学生有空余名额且无逾期。"""
        student = self.student('201', '借书同学')
        return self.run_command('BORROW', {'copy_id': fixture['a'].pk, 'student_id': student.pk},
                                fixture['a'], student)

    def check_row(self, action, expected, undo):
        """每行从相同基准重新开始；操作后核对四项，再按撤销形态核对恢复。"""
        fixture = self.baseline()
        self.assertEqual(self.values(), (6, 2, 2, 1))
        action(fixture)
        self.assertEqual(self.values(), expected)
        self.assertEqual((Operation.objects.count(), RequestReceipt.objects.count()), (1, 1))
        undo(fixture)
        self.assertEqual(self.values(), (6, 2, 2, 1))

    @staticmethod
    def reopen(loan, copy):
        """同日撤销归还/遗失后的夹具形态；真实 UNDO 命令属 E3，合并 3.3 后再复验。"""
        Loan.objects.filter(pk=loan.pk).update(status='ACTIVE', ended_at=None,
                                               return_condition=None, damage_note=None)
        BookCopy.objects.filter(pk=copy.pk).update(condition='GOOD')

    def test_row_borrow_available_copy(self):
        self.check_row(self.borrow_a_new_student, (6, 1, 3, 1),
                       lambda f: Loan.objects.filter(copy=f['a']).update(status='VOIDED', ended_at=None))

    def test_row_renew_same_day_due_copy(self):
        self.check_row(lambda f: self.run_command('RENEW', {'loan_id': f['loan_d'].pk},
                                                  f['loan_d'], f['d'], f['s_d']), (6, 2, 2, 1),
                       lambda f: Loan.objects.filter(pk=f['loan_d'].pk).update(
                           due_on=date(2026, 12, 16), renew_count=0))

    def test_row_return_overdue_copy_good(self):
        self.check_row(lambda f: self.run_command(
            'RETURN', {'loan_id': f['loan_c'].pk, 'return_condition': 'GOOD', 'damage_note': ''},
            f['loan_c'], f['c'], f['s_c']), (6, 3, 1, 0),
            lambda f: self.reopen(f['loan_c'], f['c']))

    def test_row_return_overdue_copy_damaged(self):
        self.check_row(lambda f: self.run_command(
            'RETURN', {'loan_id': f['loan_c'].pk, 'return_condition': 'DAMAGED', 'damage_note': '封面破损'},
            f['loan_c'], f['c'], f['s_c']), (6, 2, 1, 0),
            lambda f: self.reopen(f['loan_c'], f['c']))

    def test_row_repair_damaged_copy(self):
        self.check_row(lambda f: self.run_command('REPAIR', {'copy_id': f['e'].pk}, f['e']),
                       (6, 3, 2, 1),
                       lambda f: BookCopy.objects.filter(pk=f['e'].pk).update(condition='DAMAGED'))

    def test_row_mark_lost_overdue_copy(self):
        self.check_row(lambda f: self.run_command('MARK_LOST', {'loan_id': f['loan_c'].pk},
                                                  f['loan_c'], f['c'], f['s_c']), (6, 2, 1, 0),
                       lambda f: self.reopen(f['loan_c'], f['c']))

    def test_row_register_new_good_copy(self):
        self.check_row(lambda f: self.run_command(
            'REGISTER_COPY', {'copy_code': 'H', 'title': '模拟H', 'author': '模拟作者'}),
            (7, 3, 2, 1),
            lambda f: BookCopy.objects.filter(copy_code='H').update(is_effective=False))

    # ---------- AC-4.2.4 ----------

    def test_beijing_midnight_and_client_timezones_use_the_server_instant(self):
        self.baseline()
        for hours in (-12, -3, 0, 14):
            with self.subTest(hours=hours), django_timezone.override(timezone(timedelta(hours=hours))):
                self.assertEqual(self.values(instant=datetime(2026, 12, 16, 15, 59, tzinfo=timezone.utc)),
                                 (6, 2, 2, 1))
                self.assertEqual(self.values(instant=datetime(2026, 12, 16, 16, 0, tzinfo=timezone.utc)),
                                 (6, 2, 2, 2))
        self.assertEqual(self.values(), (6, 2, 2, 1))
        self.assertEqual(self.values(instant=datetime(2026, 12, 17, 12, tzinfo=timezone.utc)), (6, 2, 2, 2))

    # ---------- AC-4.2.5 ----------

    def test_quadruple_never_mixes_two_states_during_an_independent_commit(self):
        fixture = self.baseline()
        path = connections['default'].settings_dict['NAME']
        self.assertTrue(Path(path).is_file())
        self.assertEqual(path, connections['read'].settings_dict['NAME'])
        ready, finished = Event(), Event()
        failures, threads = [], []
        original = QuerySet.count
        started = []

        def writer():
            connection = sqlite3.connect(path, timeout=5)
            try:
                connection.execute('BEGIN IMMEDIATE')
                connection.execute("UPDATE loans_loan SET status='RETURNED',ended_at=?,"
                                   "return_condition='GOOD' WHERE id=?",
                                   ('2026-12-16 12:00:00', fixture['loan_c'].pk))
                ready.set()
                connection.commit()
            except Exception as error:
                failures.append(error)
            finally:
                connection.close()
                finished.set()

        def counted(records):
            total = original(records)
            if records.model is Loan and records.db == 'read' and not started:
                started.append(total)
                thread = Thread(target=writer)
                threads.append(thread)
                thread.start()
                self.assertTrue(ready.wait(3))
                self.assertFalse(finished.is_set())
            return total

        with patch.object(QuerySet, 'count', counted):
            old = self.values()
        for thread in threads:
            thread.join(6)
            self.assertFalse(thread.is_alive())
        self.assertFalse(failures)
        self.assertEqual(started, [2])
        self.assertEqual(old, (6, 2, 2, 1))
        self.assertEqual(self.values(), (6, 3, 1, 0))
        print('DASHBOARD_READ_SNAPSHOT ' + json.dumps({'before': list(old), 'after': [6, 3, 1, 0],
              'same_file_independent_writer': True, 'mixed_states_rejected': True}))

    # ---------- AC-4.2.6 ----------

    def test_failed_write_rolls_back_and_invalid_sessions_read_nothing(self):
        fixture = self.baseline()
        baseline, state = self.values(), self.state()
        original = RequestReceipt.save

        def fail_after_receipt(receipt, *args, **kwargs):
            original(receipt, *args, **kwargs)
            raise RuntimeError('injected after receipt write')

        with patch.object(RequestReceipt, 'save', fail_after_receipt), \
                self.assertLogs('library_core.commands', 'ERROR'), self.assertRaises(DomainError) as failure:
            self.run_command('RETURN', {'loan_id': fixture['loan_c'].pk, 'return_condition': 'GOOD',
                                        'damage_note': ''}, fixture['loan_c'], fixture['c'], fixture['s_c'])
        self.assertEqual(failure.exception.code, 'INTERNAL_ERROR')
        self.assertEqual(self.values(), baseline)
        self.assertEqual(self.state(), state)
        fixture['loan_c'].refresh_from_db()
        self.assertEqual(fixture['loan_c'].status, 'ACTIVE')

        self.assertEqual(self.client.get(self.url).status_code, 302)
        with self.assertRaises(DomainError) as rejected:
            query('dashboard', {}, AnonymousUser())
        self.assertEqual((rejected.exception.code, rejected.exception.status), ('AUTH_REQUIRED', 401))

        self.client.force_login(self.account)
        self.client.post('/logout')
        self.assertEqual(self.client.get(self.url).status_code, 302)
        with self.assertRaises(DomainError):
            query('dashboard', {}, AnonymousUser())

        self.client.force_login(self.account)
        Session.objects.filter(session_key=self.client.session.session_key).update(
            expire_date=django_timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.get(self.url).status_code, 302)

        self.client.force_login(self.account)
        get_user_model().objects.filter(pk=self.account.pk).update(is_active=False)
        self.assertEqual(self.client.get(self.url).status_code, 302)
        with self.assertRaises(DomainError) as rejected:
            query('dashboard', {}, self.account)
        self.assertEqual((rejected.exception.code, rejected.exception.status), ('AUTH_REQUIRED', 401))

    def test_unknown_filters_and_payloads_are_rejected_without_writes(self):
        self.baseline()
        before = self.state()
        for filters in ({'page': 1}, {'today': '2026-12-16'}, {'copy_code': 'A'}):
            with self.subTest(filters=filters), self.assertRaises(DomainError) as rejected:
                self.result(filters)
            self.assertEqual((rejected.exception.code, rejected.exception.status), ('INVALID_INPUT', 400))
        self.assertEqual(self.state(), before)

    def test_refresh_does_not_write_operations_versions_or_receipts(self):
        self.baseline()
        before = self.state()
        self.client.force_login(self.account)
        for _ in range(3):
            with patch('library_core.queries.server_now', return_value=self.instant):
                self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.state(), before)
        self.assertEqual(Operation.objects.count(), 0)
        self.assertEqual(RequestReceipt.objects.count(), 0)
