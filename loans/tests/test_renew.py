from dataclasses import replace
from datetime import date, datetime, timezone
from unittest.mock import patch
from uuid import uuid4
import json
import sqlite3
import threading
from django.test import TransactionTestCase, Client
from django.db import connections
from django.db.models.query import QuerySet
from django.contrib.auth.models import AnonymousUser
from accounts.tests.test_auth import FormParser
from library_core.commands import execute
from library_core.errors import DomainError
from library_core.models import Operation, OperationResource, RequestReceipt
from library_core.serialization import loads_object
from loans.models import Loan
from catalog.models import BookCopy
from students.models import Student
from .test_borrow import BorrowFixture


class RenewTests(BorrowFixture, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.loan = Loan.objects.create(copy=self.copy, student=self.student, borrowed_on=date(2026,12,9), due_on=date(2026,12,23))
        self.payload = {'loan_id': self.loan.pk}
        self.context = replace(self.context, expected_versions=self.versions())

    def versions(self):
        result = super().versions()
        if hasattr(self, 'loan'):
            self.loan.refresh_from_db()
            result[f'LOAN:{self.loan.pk}'] = self.loan.version
        return result

    def borrow(self, payload=None, context=None):
        with patch('library_core.commands.server_now', return_value=datetime(2026,12,23,1,tzinfo=timezone.utc)):
            return execute('RENEW', self.payload if payload is None else payload, context or self.context)

    def state(self):
        return tuple(list(model.objects.order_by('pk').values()) for model in [Loan, BookCopy, Student, Operation, OperationResource, RequestReceipt])

    def test_success_exact_audit_and_idempotency(self):
        original = self.state()
        result = self.borrow()
        self.loan.refresh_from_db()
        self.assertEqual((self.loan.due_on,self.loan.renew_count,self.loan.version), (date(2026,12,30),1,2))
        self.assertEqual((self.loan.borrowed_on,self.loan.status), (date(2026,12,9),'ACTIVE'))
        self.assertEqual(set(self.versions().values()), {2})
        expected = original[:3]
        expected[0][0].update(due_on=date(2026,12,30),renew_count=1,version=2)
        expected[1][0]['version']=2
        expected[2][0]['version']=2
        self.assertEqual(self.state()[:3],expected)

        operation = Operation.objects.get()
        key = f'LOAN:{self.loan.pk}'
        self.assertEqual(loads_object(operation.before_fields), {key: {'due_on':'2026-12-23','renew_count':0}})
        self.assertEqual(loads_object(operation.after_fields), {key: {'due_on':'2026-12-30','renew_count':1}})
        self.assertEqual(set(OperationResource.objects.values_list('resource_type','resource_id')), {('COPY',self.copy.pk),('STUDENT',self.student.pk)})
        self.assertEqual(self.borrow(),result)
        self.assert_reject('IDEMPOTENCY_CONFLICT',context=replace(self.context,expected_versions=self.versions()))
        self.assertEqual((Operation.objects.count(),RequestReceipt.objects.count()),(1,1))

    def test_records_filters_and_edge_projections(self):
        from library_core.queries import query
        self.client.force_login(self.account)
        BookCopy.objects.filter(pk=self.copy.pk).update(title='长' * 200)
        for filters in [{'title':'长'*200}, {'student_id':str(self.student.pk)}, {'copy_id':str(self.copy.pk)}, {'status':'ACTIVE'}, {'copy_code':'007','name':'模拟学生','class_name':'一班','student_no':'007'}]:
            response=self.client.get('/loans/records',filters)
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.context['listing']['total'],1)
        self.assertEqual(self.client.get('/loans/records',{'status':'LOST'}).context['listing']['total'],0)
        for path in ['/loans/records?unknown=x','/loans/records?page=1&page=2','/loans/records?status=BAD']:
            response=self.client.get(path);self.assertEqual(response.status_code,400)
            self.assertContains(response,'借阅记录查询未完成',status_code=400)
        self.existing(date(2099,1,1))
        response=self.client.get('/loans/records',{'page_size':1})
        self.assertContains(response,'下一页')
        self.assertEqual(len(self.client.get('/loans/records',{'page_size':1,'page':2}).context['listing']['items']),1)
        Loan.objects.filter(pk=self.loan.pk).update(status='VOIDED',due_on=date.max)
        replacement=Loan.objects.create(copy=self.copy,student=self.student,borrowed_on=date(2026,12,9),due_on=date(2099,1,1))
        item=query('renew_form',self.payload,self.account)
        self.assertIsNone(item['new_due_on']);self.assertFalse(item['can_renew'])
        self.assertEqual(item['copy']['current_loan_id'],replacement.pk)
        self.assertFalse(item['copy']['is_available'])
        self.assertContains(self.client.get(f'/loans/{self.loan.pk}/renew'),'disabled')
        Student.objects.filter(pk=self.student.pk).update(is_effective=False)
        self.assertEqual(self.client.get('/loans/records').context['listing']['total'],0)

    def test_mixed_students_list_matches_single_renewal_eligibility(self):
        from library_core.queries import query
        other_student=Student.objects.create(class_name='二班',student_no='008',name='其他学生')
        other_copy=BookCopy.objects.create(copy_code='other',title='其他图书',author='作者')
        overdue=Loan.objects.create(copy=other_copy,student=other_student,borrowed_on=date(2026,12,1),due_on=date(2026,12,22))
        self.client.force_login(self.account)
        with patch('library_core.queries.server_now',return_value=datetime(2026,12,23,1,tzinfo=timezone.utc)):
            response=self.client.get('/loans/records')
            self.assertEqual(response.status_code,200)
            items={item['loan_id']:item for item in response.context['listing']['items']}
            single=query('renew_form',self.payload,self.account)
        self.assertTrue(items[self.loan.pk]['can_renew'])
        self.assertEqual(items[self.loan.pk]['can_renew'],single['can_renew'])
        self.assertEqual(items[self.loan.pk]['renew_block_code'],single['renew_block_code'])
        self.assertFalse(items[overdue.pk]['can_renew'])
        self.assertEqual(items[overdue.pk]['renew_block_code'],'OVERDUE_BLOCKED')

    def test_domain_order_and_full_rollback(self):
        Loan.objects.filter(pk=self.loan.pk).update(status='VOIDED',renew_count=1)
        self.assert_reject('ALREADY_ENDED')
        Loan.objects.filter(pk=self.loan.pk).update(status='ACTIVE')
        self.assert_reject('RENEW_NOT_ALLOWED')
        Loan.objects.filter(pk=self.loan.pk).update(renew_count=0,due_on=date(2026,12,22))
        self.assert_reject('OVERDUE_BLOCKED')
        Loan.objects.filter(pk=self.loan.pk).update(due_on=date(2026,12,23))
        other=self.existing(date(2026,12,22))
        self.assert_reject('OVERDUE_BLOCKED')
        Loan.objects.filter(pk=other.pk).update(status='VOIDED')
        self.borrow()

    def test_payload_identity_versions_and_invalidated_resources(self):
        for value in [True,0,-1,'1',None,2**63]:self.assert_reject('INVALID_INPUT',{'loan_id':value})
        self.assert_reject('INVALID_INPUT',dict(self.payload,due_on='2020-01-01'))
        self.assert_reject('INVALID_INPUT',context=replace(self.context,expected_versions={}))
        self.assert_reject('STALE_VERSION',context=replace(self.context,expected_versions={k:2 for k in self.versions()}))
        self.assert_reject('AUTH_REQUIRED',context=replace(self.context,account=AnonymousUser()))
        self.assert_reject('OPERATOR_REQUIRED',context=replace(self.context,operator_id=None))
        Student.objects.update(is_effective=False)
        self.assert_reject('NOT_FOUND')

    def test_beijing_midnight_and_full_limit(self):
        self.existing(date(2026,12,24))
        with patch('library_core.commands.server_now',return_value=datetime(2026,12,23,15,59,59,tzinfo=timezone.utc)):
            execute('RENEW',self.payload,self.context)
        Loan.objects.filter(pk=self.loan.pk).update(renew_count=0,due_on=date(2026,12,23))
        context=replace(self.context,request_id=str(uuid4()),expected_versions=self.versions())
        before=self.state()
        with patch('library_core.commands.server_now',return_value=datetime(2026,12,23,16,tzinfo=timezone.utc)),self.assertRaises(DomainError) as error:
            execute('RENEW',self.payload,context)
        self.assertEqual(error.exception.code,'OVERDUE_BLOCKED');self.assertEqual(before,self.state())

    def test_failure_after_each_write_rolls_back(self):
        for model in [Loan,BookCopy,Student,Operation,RequestReceipt]:
            original=model.save
            def fail(instance,*args,**kwargs):
                original(instance,*args,**kwargs)
                raise RuntimeError('injected after write')
            with self.subTest(model=model.__name__),patch.object(model,'save',fail),self.assertLogs('library_core.commands',level='ERROR'):
                self.assert_reject('INTERNAL_ERROR')
        original=QuerySet.bulk_create
        def fail_bulk(qs,*args,**kwargs):
            result=original(qs,*args,**kwargs)
            if qs.model is OperationResource:raise RuntimeError('after relations')
            return result
        with patch.object(QuerySet,'bulk_create',fail_bulk),self.assertLogs('library_core.commands',level='ERROR'):
            self.assert_reject('INTERNAL_ERROR')
        self.borrow()

    def test_file_database_lock_and_commit_busy_retry(self):
        path=connections['default'].settings_dict['NAME']
        db=sqlite3.connect(path,timeout=0)
        try:
            db.execute('BEGIN IMMEDIATE');self.assert_reject('BUSY')
        finally:db.rollback();db.close()
        reader=sqlite3.connect(path,timeout=0)
        try:
            reader.execute('BEGIN');reader.execute('SELECT count(*) FROM loans_loan').fetchone()
            self.assert_reject('BUSY')
        finally:reader.rollback();reader.close()
        self.borrow()

    def test_two_independent_connections_only_one_renewal(self):
        barrier=threading.Barrier(2);responses=[];ids=[]
        def worker():
            try:
                connections['default'].ensure_connection();ids.append(id(connections['default'].connection));barrier.wait(5)
                try:responses.append({'result':self.borrow(context=replace(self.context,request_id=str(uuid4())))})
                except DomainError as error:responses.append({'error':error.code})
            finally:connections.close_all()
        threads=[threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:thread.start()
        for thread in threads:thread.join(12);self.assertFalse(thread.is_alive())
        self.assertEqual(len(set(ids)),2);self.assertEqual(sum('result' in r for r in responses),1)
        self.loan.refresh_from_db();self.assertEqual((self.loan.due_on,self.loan.renew_count),(date(2026,12,30),1))
        self.assertEqual(Operation.objects.count(),1)
        print('RENEW_RACE '+json.dumps({'responses':responses,'final':self.state()[0]},default=str))

    def test_real_http_csrf_retry_and_logout(self):
        client=Client(enforce_csrf_checks=True);client.force_login(self.account)
        url=f'/loans/{self.loan.pk}/renew'
        before=self.state();response=client.get(url);self.assertEqual(response.status_code,200);self.assertEqual(before,self.state())
        parser=FormParser();parser.feed(response.content.decode());fields=parser.forms[0]['hidden']
        self.assertEqual(loads_object(fields['expected_versions']),self.versions())
        self.assertEqual(client.post(url,dict(fields,csrfmiddlewaretoken='')).status_code,403)
        missing=client.post(url,fields);self.assertEqual(missing.status_code,400)
        parser=FormParser();parser.feed(missing.content.decode());corrected=parser.forms[0]['hidden'];corrected['operator_id']=str(self.operator.pk)
        with patch('library_core.commands.server_now',return_value=datetime(2026,12,23,1,tzinfo=timezone.utc)):
            response=client.post(url,corrected)
        self.assertEqual(response.status_code,303);self.assertEqual(client.get(response['Location']).status_code,200)
        self.assertEqual(client.post(url,corrected).status_code,303)
        client.post('/logout',{'csrfmiddlewaretoken':client.cookies['csrftoken'].value})
        self.assertEqual(client.get(url).status_code,302);self.assertEqual(client.get('/loans/records').status_code,302)


from django.test import SimpleTestCase


class RenewRestartTests(SimpleTestCase):
    def test_fresh_process_receipt_query_and_original_uuid_replay(self):
        import os
        import sys
        import tempfile
        import subprocess
        from pathlib import Path
        from django.conf import settings
        with tempfile.TemporaryDirectory(prefix='renew-restart-') as directory:
            env=dict(os.environ,LIBRARY_DATABASE_PATH=str(Path(directory)/'renew.sqlite3'),PYTHONIOENCODING='utf-8')
            def run(*args):
                return subprocess.run([sys.executable,*args],cwd=settings.BASE_DIR,env=env,check=True,capture_output=True,text=True,encoding='utf-8',timeout=60).stdout
            run('manage.py','migrate','--noinput')
            setup="""import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
import django
django.setup()
from django.contrib.auth import get_user_model
from accounts.models import Operator
from catalog.models import BookCopy
from students.models import Student
from loans.models import Loan
from datetime import date
get_user_model().objects.create_user('renew-restart')
Operator.objects.create(name='管理员',student_no='007')
c=BookCopy.objects.create(copy_code='007',title='图书',author='作者')
s=Student.objects.create(class_name='一班',student_no='007',name='学生')
Loan.objects.create(copy=c,student=s,borrowed_on=date(2026,12,9),due_on=date(2026,12,23))
"""
            run('-c',setup)
            request=str(uuid4())
            renew="""import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
import django
django.setup()
from django.contrib.auth import get_user_model
from accounts.operator_context import OperatorContext
from library_core.commands import execute
from library_core.queries import query
from library_core.serialization import dumps
from unittest.mock import patch
from datetime import datetime,timezone
account=get_user_model().objects.get()
ctx=OperatorContext(account,1,REQUEST,{'COPY:1':1,'STUDENT:1':1,'LOAN:1':1})
with patch('library_core.commands.server_now',return_value=datetime(2026,12,23,1,tzinfo=timezone.utc)):
    result=execute('RENEW',{'loan_id':1},ctx)
assert query('request_receipt',{'request_id':REQUEST},account)['result']==result
print(dumps(result))
""".replace('REQUEST',repr(request))
            result=json.loads(run('-c',renew));self.assertEqual(json.loads(run('-c',renew)),result)
            from contextlib import closing
            with closing(sqlite3.connect(env['LIBRARY_DATABASE_PATH'])) as db:
                self.assertEqual(db.execute('SELECT due_on,renew_count,version FROM loans_loan').fetchall(),[('2026-12-30',1,2)])
                self.assertEqual(db.execute('SELECT count(*) FROM library_core_operation').fetchone()[0],1)
                self.assertEqual(db.execute('SELECT count(*) FROM library_core_requestreceipt').fetchone()[0],1)
            print('RENEW_RESTART '+json.dumps({'receipt':result,'fresh_process_replay':'OK'}))

