from datetime import date, datetime, timezone
from unittest.mock import patch
from django.test import TransactionTestCase
from loans.tests.test_borrow import BorrowFixture
from library_core.queries import query
from library_core.errors import DomainError
from students.policies import borrow_eligibility


class EligibilityTests(BorrowFixture, TransactionTestCase):
    def state(self):
        from catalog.models import BookCopy
        from students.models import Student
        from loans.models import Loan
        from library_core.models import Operation, OperationResource, RequestReceipt
        return {model._meta.label: list(model.objects.order_by('pk').values())
                for model in (Student, BookCopy, Loan, Operation, OperationResource, RequestReceipt)}

    def test_multiple_overdue_preview_and_http_refusal_match_without_writes(self):
        self.existing(date(2026, 12, 10))
        self.existing(date(2026, 12, 11))
        instant = datetime(2026, 12, 11, 16, tzinfo=timezone.utc)
        before = self.state()
        with patch('library_core.queries.server_now', return_value=instant):
            student = query('borrow_form', self.payload, self.account)['student']
        self.assertEqual(student['active_loan_count'], 2)
        self.assertEqual(student['overdue_due_dates'], ['2026-12-10', '2026-12-11'])
        self.client.force_login(self.account)
        with patch('library_core.commands.server_now', return_value=instant):
            with self.assertRaises(DomainError) as raised:
                self.borrow()
            response = self.client.post('/loans', dict(self.payload, operator_id=self.operator.pk,
                request_id=self.context.request_id, expected_versions=__import__('json').dumps(self.versions())))
        self.assertEqual(raised.exception.message, student['borrow_eligibility_message'])
        self.assertEqual(response.status_code, 409)
        self.assertContains(response, '2026-12-10', status_code=409)
        self.assertContains(response, '2026-12-11', status_code=409)
        self.assertEqual(before, self.state())

    def test_active_filter_today_boundary_and_limit(self):
        facts = [{'status': status, 'due_on': date(2026,12,1)}
                 for status in ('RETURNED','LOST','VOIDED')]
        facts.append({'status':'ACTIVE','due_on':date(2026,12,12)})
        result = borrow_eligibility(facts,date(2026,12,12))
        self.assertIsNone(result['borrow_block_code'])
        self.assertEqual(result['active_due_dates'],['2026-12-12'])
        self.assertEqual(borrow_eligibility(facts,date(2026,12,13))['borrow_block_code'],'OVERDUE_BLOCKED')
        facts.append({'status':'ACTIVE','due_on':date(2026,12,13)})
        result = borrow_eligibility(facts,date(2026,12,12))
        self.assertEqual(result['borrow_block_code'],'LIMIT_REACHED')
        self.assertIn('上限两册',result['borrow_eligibility_message'])

    def test_real_preview_pages_and_expired_identity_hide_dates(self):
        self.existing(date(2026,12,10))
        self.existing(date(2026,12,11))
        self.client.force_login(self.account)
        instant = datetime(2026,12,12,1,tzinfo=timezone.utc)
        with patch('library_core.queries.server_now',return_value=instant):
            for params in ({'copy_id':self.copy.pk}, self.payload):
                response = self.client.get('/loans',params)
                self.assertContains(response,'当前逾期阻断')
                self.assertContains(response,'2026-12-10')
                self.assertContains(response,'2026-12-11')
            from loans.models import Loan
            Loan.objects.update(due_on=date(2026,12,20))
            for params in ({'copy_id':self.copy.pk}, self.payload):
                self.assertContains(self.client.get('/loans',params),'额度已满，上限两册')
        self.client.post('/logout')
        from django.test import Client
        for client in (self.client, Client()):
            for response in (client.get('/loans',self.payload),
                             client.get('/loans',{'copy_id':self.copy.pk}),
                             client.post('/loans',self.payload)):
                self.assertEqual(response.status_code,302)
                for sensitive in ('模拟学生','2026-12-10','2026-12-20'):
                    self.assertNotIn(sensitive,response.content.decode())

    def test_other_window_fills_limit_old_form_then_fresh_form_refused(self):
        import json
        from uuid import uuid4
        from dataclasses import replace
        from accounts.tests.test_auth import FormParser
        from catalog.models import BookCopy
        self.existing(date(2099,1,1))
        self.client.force_login(self.account)
        preview = self.client.get('/loans',self.payload)
        parser = FormParser()
        parser.feed(preview.content.decode())
        old = dict(parser.forms[0]['hidden'],operator_id=str(self.operator.pk))
        other = BookCopy.objects.create(copy_code='other-window',title='另一窗口',author='模拟')
        self.borrow({'copy_id':other.pk,'student_id':self.student.pk},
            replace(self.context,request_id=str(uuid4()),
                    expected_versions={f'COPY:{other.pk}':other.version,
                                       f'STUDENT:{self.student.pk}':self.student.version}))
        before = self.state()
        stale = self.client.post('/loans',old)
        self.assertContains(stale,'STALE_VERSION',status_code=409)
        self.assertContains(stale,'刷新',status_code=409)
        self.assertEqual(before,self.state())
        refreshed = self.client.get('/loans',self.payload)
        parser = FormParser()
        parser.feed(refreshed.content.decode())
        fresh = dict(parser.forms[0]['hidden'],operator_id=str(self.operator.pk))
        self.assertEqual(json.loads(fresh['expected_versions']),self.versions())
        refused = self.client.post('/loans',fresh)
        self.assertContains(refused,'LIMIT_REACHED',status_code=409)
        self.assertContains(refused,'上限两册',status_code=409)
        self.assertEqual(before,self.state())

    def test_real_projection_and_confirmation_sort_dates_and_keep_duplicates(self):
        import re
        for day in (11, 10, 10):
            self.existing(date(2026,12,day))
        expected = ['2026-12-10','2026-12-10','2026-12-11']
        instant = datetime(2026,12,12,1,tzinfo=timezone.utc)
        self.client.force_login(self.account)
        before = self.state()
        with patch('library_core.queries.server_now',return_value=instant):
            student = query('borrow_form',self.payload,self.account)['student']
            response = self.client.get('/loans',self.payload)
        self.assertEqual(student['active_due_dates'],expected)
        self.assertEqual(student['overdue_due_dates'],expected)
        self.assertEqual(response.status_code,200)
        html = response.content.decode()
        for section in ('逾期到期日：','活动借阅到期日：'):
            text = html.split(section,1)[1].split('</p>',1)[0]
            self.assertEqual(re.findall(r'2026-12-\d{2}',text)[:3],expected)
        self.assertEqual(before,self.state())

    def test_write_core_blocks_after_next_beijing_midnight(self):
        self.existing(date(2026,12,12))
        before = self.state()
        with patch('library_core.commands.server_now',
                   return_value=datetime(2026,12,12,16,tzinfo=timezone.utc)):
            with self.assertRaises(DomainError) as raised:
                self.borrow()
        self.assertEqual(raised.exception.code,'OVERDUE_BLOCKED')
        self.assertIn('2026-12-12',raised.exception.message)
        self.assertEqual(before,self.state())
