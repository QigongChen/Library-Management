import re
from html import unescape
from django.test import TransactionTestCase
from library_core.models import UndoRecord
from .test_queries import HistoryFixture

class HistoryViewsTests(HistoryFixture, TransactionTestCase):
    def test_auth_and_render(self):
        self.assertEqual(self.client.get('/history').status_code,302)
        self.assertEqual(self.client.get('/history/query').status_code,401)
        self.operation()
        self.client.force_login(self.account)
        response=self.client.get('/history')
        self.assertContains(response,'007')
        self.assertNotContains(response,'<script>')
        self.assertEqual(self.client.get('/history/query?unknown=x').status_code,400)
        self.assertEqual(self.client.post('/history').status_code,405)
        self.client.logout()
        self.assertEqual(self.client.get('/history').status_code,302)
        self.assertEqual(self.client.get('/history/query').status_code,401)

    def test_expired_session(self):
        from django.contrib.sessions.models import Session
        from django.utils import timezone
        from datetime import timedelta
        self.client.force_login(self.account)
        Session.objects.update(expire_date=timezone.now()-timedelta(seconds=1))
        self.assertEqual(self.client.get('/history').status_code,302)
        self.assertEqual(self.client.get('/history/query').status_code,401)

    def test_error_filters_and_anonymous_priority(self):
        self.assertEqual(self.client.get('/history/query?name=a&name=b').status_code,401)
        self.client.force_login(self.account)
        response=self.client.get('/history?copy_code=001&bad=x')
        self.assertEqual(response.status_code,400)
        self.assertContains(response,'value="001"',status_code=400)
        self.assertNotContains(response,'无匹配历史',status_code=400)
        self.assertNotContains(response,'共 ',status_code=400)

    def test_inactive_and_chinese_labels(self):
        self.copy.is_effective=False
        self.copy.save()
        self.operation('RETURN', after={'LOAN:1':{'status':'RETURNED','return_condition':'DAMAGED'}})
        self.client.force_login(self.account)
        response=self.client.get('/history')
        self.assertContains(response,'资料已失效')
        self.assertContains(response,'结束方式 归还')
        self.assertContains(response,'册况 破损')

    def test_duplicate_parameters_rejected_after_login(self):
        self.client.force_login(self.account)
        for url in ('/history?name=a&name=b','/history/query?name=a&name=b'):
            self.assertEqual(self.client.get(url).status_code,400)

    def test_filter_validation_matches_other_pages(self):
        self.client.force_login(self.account)
        self.assertEqual(self.client.get('/history/query?copy_code='+'9'*65).status_code,400)
        self.assertEqual(self.client.get('/history/query?name='+'林'*101).status_code,400)
        self.assertEqual(self.client.get('/history/query?copy_code='+'9'*64).status_code,200)
        self.assertEqual(self.client.get('/history?copy_code='+'9'*65).status_code,400)

    def test_pagination_links_preserve_filters(self):
        ops=[self.operation() for _ in range(21)]
        self.client.force_login(self.account)
        first=self.client.get('/history?copy_code=001&page_size=1')
        self.assertContains(first,'共 21 条')
        self.assertContains(first,'#'+str(ops[-1].pk)+' 借出')
        next_url='/history'+unescape(re.search(r'href="(\?[^"]*page=2[^"]*)"',first.content.decode()).group(1))
        self.assertIn('copy_code=001',next_url)
        self.assertIn('page_size=1',next_url)
        second=self.client.get(next_url)
        self.assertEqual(second.status_code,200)
        self.assertContains(second,'#'+str(ops[-2].pk)+' 借出')
        self.assertContains(second,'copy_code=001')
        previous_url='/history'+unescape(re.search(r'href="(\?[^"]*page=1[^"]*)"',second.content.decode()).group(1))
        self.assertIn('copy_code=001',previous_url)
        self.assertIn('page_size=1',previous_url)

    def test_undo_record_renders(self):
        renew=self.operation('RENEW',{'LOAN:1':{'due_on':'2026-12-15'}},{'LOAN:1':{'due_on':'2026-12-22'}})
        undo=self.operation('UNDO',after={'LOAN:1':{'due_on':'2026-12-15'}})
        UndoRecord.objects.create(target_operation=renew,undo_operation=undo,reason='录入错误',
            account=self.account,operator=self.operator,operator_name='管理员',operator_student_no='009',
            occurred_at=undo.occurred_at)
        self.client.force_login(self.account)
        response=self.client.get('/history')
        self.assertContains(response,'（已撤销）')
        self.assertContains(response,'撤销 #'+str(undo.pk)+'：录入错误')
        self.assertContains(response,'管理员 009')
