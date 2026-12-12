from dataclasses import replace
from datetime import date, datetime, timezone, timedelta
from unittest.mock import patch
from uuid import uuid4
import json
import sqlite3
import threading

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import connections, IntegrityError, transaction
from django.db.models.query import QuerySet
from django.test import TransactionTestCase, Client, RequestFactory
from accounts.models import Operator
from accounts.operator_context import OperatorContext
from catalog.models import BookCopy
from students.models import Student
from library_core.commands import execute
from library_core.queries import query
from library_core.errors import DomainError
from library_core.models import Operation, OperationResource, RequestReceipt
from library_core.serialization import loads_object, dumps
from accounts.tests.test_auth import FormParser
from loans.models import Loan


class BorrowFixture:
    databases = {'default','read'}

    def setUp(self):
        self.account = get_user_model().objects.create_user('borrow-shared')
        self.operator = Operator.objects.create(name='模拟管理员', student_no='007')
        self.copy = BookCopy.objects.create(copy_code='007', title='模拟图书', author='模拟')
        self.student = Student.objects.create(class_name='一班', student_no='007', name='模拟学生')
        self.payload = {'copy_id':self.copy.pk,'student_id':self.student.pk}
        self.context = OperatorContext(self.account,self.operator.pk,str(uuid4()),self.versions())

    def versions(self):
        self.copy.refresh_from_db();self.student.refresh_from_db()
        return {f'COPY:{self.copy.pk}':self.copy.version,f'STUDENT:{self.student.pk}':self.student.version}

    def borrow(self, payload=None, context=None):
        return execute('BORROW', self.payload if payload is None else payload, context or self.context)

    def state(self):
        return (Loan.objects.count(),Operation.objects.count(),OperationResource.objects.count(),
                RequestReceipt.objects.count(),self.versions())

    def assert_reject(self, code, payload=None, context=None):
        before=self.state()
        with self.assertRaises(DomainError) as error:self.borrow(payload,context)
        self.assertEqual(error.exception.code,code)
        self.assertEqual(before,self.state())

    def existing(self, due=None):
        copy=BookCopy.objects.create(copy_code=str(uuid4()), title='模拟其他', author='模拟')
        return Loan.objects.create(copy=copy,student=self.student,borrowed_on=date(2026,12,1),due_on=due or date(2099,1,1))


class BorrowServicesTests(BorrowFixture, TransactionTestCase):
    def test_normal_snapshot_dates_versions_receipt_and_replay(self):
        instant=datetime(2026,12,11,16,0,tzinfo=timezone.utc)
        with patch('library_core.commands.server_now',return_value=instant):result=self.borrow()
        loan=Loan.objects.get();op=Operation.objects.get()
        self.assertEqual((loan.borrowed_on,loan.due_on,loan.renew_count,loan.status,loan.version),
                         (date(2026,12,12),date(2026,12,26),0,'ACTIVE',1))
        self.assertEqual(self.state()[:4],(1,1,2,1))
        self.assertEqual(self.versions(),{f'COPY:{self.copy.pk}':2,f'STUDENT:{self.student.pk}':2})
        self.assertEqual(loads_object(op.before_fields),{})
        self.assertEqual(loads_object(op.after_fields), {f'LOAN:{loan.pk}': {
            'copy_id': self.copy.pk, 'student_id': self.student.pk,
            'borrowed_on': '2026-12-12', 'due_on': '2026-12-26', 'renew_count': 0,
            'status': 'ACTIVE', 'ended_at': None, 'return_condition': None, 'damage_note': None}})
        self.assertEqual(op.occurred_at,instant)
        self.assertEqual((op.operator_name,op.operator_student_no),('模拟管理员','007'))
        self.assertIn('2026-12-26',result['message'])
        self.assertEqual(self.borrow(),result)
        self.assertEqual(query('request_receipt',{'request_id':self.context.request_id},self.account)['result'],result)
        self.assert_reject('IDEMPOTENCY_CONFLICT',context=replace(self.context,expected_versions=self.versions()))

    def test_ac_fixed_december_ninth_fourteen_days(self):
        with patch('library_core.commands.server_now',return_value=datetime(2026,12,9,1,tzinfo=timezone.utc)):self.borrow()
        self.assertEqual((Loan.objects.get().borrowed_on,Loan.objects.get().due_on),(date(2026,12,9),date(2026,12,23)))

    def test_dates_before_beijing_midnight(self):
        with patch('library_core.commands.server_now',return_value=datetime(2026,12,11,15,59,tzinfo=timezone.utc)):self.borrow()
        self.assertEqual(Loan.objects.get().borrowed_on,date(2026,12,11))

    def test_strict_payload_and_versions(self):
        for value in [True,False,0,-1,'1',None,2**63]:
            self.assert_reject('INVALID_INPUT',dict(self.payload,copy_id=value))
        for payload in [{},dict(self.payload,due_on='2020-01-01'),dict(self.payload,account_id=1)]:
            self.assert_reject('INVALID_INPUT',payload)
        for versions in [{},{f'COPY:{self.copy.pk}':1},dict(self.versions(),**{'LOAN:1':1}),{'COPY:999':1,f'STUDENT:{self.student.pk}':1}]:
            self.assert_reject('INVALID_INPUT',context=replace(self.context,expected_versions=versions))
        self.assert_reject('STALE_VERSION',context=replace(self.context,expected_versions={k:2 for k in self.versions()}))

    def test_missing_ineffective_resources_before_version(self):
        self.assert_reject('NOT_FOUND',dict(self.payload,copy_id=999999),replace(self.context,expected_versions={}))
        for model in [BookCopy,Student]:
            model.objects.update(is_effective=False)
            self.assert_reject('NOT_FOUND')
            model.objects.update(is_effective=True)

    def test_conditions_active_limit_overdue_and_due_today(self):
        for condition in ['DAMAGED','LOST']:
            BookCopy.objects.update(condition=condition)
            self.assert_reject('COPY_UNAVAILABLE')
        BookCopy.objects.update(condition='GOOD')
        instant=datetime(2026,12,12,1,tzinfo=timezone.utc)
        loan=self.existing(date(2026,12,11))
        with patch('library_core.commands.server_now',return_value=instant):self.assert_reject('OVERDUE_BLOCKED')
        Loan.objects.filter(pk=loan.pk).update(due_on=date(2026,12,12))
        with patch('library_core.commands.server_now',return_value=instant):self.borrow()
        # Fresh versions prove domain revalidation rather than stale-form rejection.
        new=replace(self.context,request_id=str(uuid4()),expected_versions=self.versions())
        self.assert_reject('COPY_UNAVAILABLE',context=new)
        another=BookCopy.objects.create(copy_code='third',title='模拟',author='模拟')
        payload=dict(self.payload,copy_id=another.pk)
        new=replace(new,expected_versions={f'COPY:{another.pk}':1,f'STUDENT:{self.student.pk}':2})
        with patch('library_core.commands.server_now',return_value=instant):
            self.assert_reject('LIMIT_REACHED',payload,new)

    def test_identity_and_operator_snapshot_replay_conflict(self):
        self.assert_reject('AUTH_REQUIRED',context=replace(self.context,account=AnonymousUser()))
        self.assert_reject('OPERATOR_REQUIRED',context=replace(self.context,operator_id=None))
        self.borrow()
        other=Operator.objects.create(name='模拟乙',student_no='008')
        self.assert_reject('IDEMPOTENCY_CONFLICT',context=replace(self.context,operator_id=other.pk))

    def test_failure_after_every_write_rolls_back_same_id_retry(self):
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
            if qs.model is OperationResource:raise RuntimeError('after resource write')
            return result
        with patch.object(QuerySet,'bulk_create',fail_bulk),self.assertLogs('library_core.commands',level='ERROR'):
            self.assert_reject('INTERNAL_ERROR')
        self.borrow()
        self.assertEqual(self.state()[:4],(1,1,2,1))

    def test_database_constraints(self):
        loan=self.existing()
        for changes in [{'copy':loan.copy},{'status':'BAD'},{'renew_count':2},{'version':0},
                        {'ended_at':datetime.now(timezone.utc)},{'status':'RETURNED'},
                        {'status':'LOST'},{'status':'RETURNED','ended_at':datetime.now(timezone.utc),'return_condition':'DAMAGED'},
                        {'return_condition':'BAD'}]:
            fields={'copy':self.copy,'student':self.student,'borrowed_on':date.today(),'due_on':date.today()}
            fields.update(changes)
            with self.subTest(changes=changes),self.assertRaises(IntegrityError),transaction.atomic():Loan.objects.create(**fields)

    def test_real_query_projections_and_confirmation(self):
        self.borrow()
        result=query('borrow_form',self.payload,self.account)
        self.assertEqual(set(result),{'as_of','today','copy','student','versions'})
        self.assertEqual(result['copy']['unavailable_reasons'],['ON_LOAN'])
        self.assertEqual(result['student']['active_loan_count'],1)
        self.assertEqual(query('copies',{},self.account)['items'][0]['current_loan_id'],Loan.objects.get().pk)
        Loan.objects.update(due_on=date(2000,1,1))
        self.assertTrue(query('students',{},self.account)['items'][0]['has_overdue'])
        with self.assertRaises(DomainError):query('borrow_form',dict(self.payload,unknown=1),self.account)
        Student.objects.update(is_effective=False)
        with self.assertRaises(DomainError) as error:query('borrow_form',self.payload,self.account)
        self.assertEqual(error.exception.code,'NOT_FOUND')

    def test_ended_past_due_loans_do_not_consume_quota_or_current_overdue(self):
        ended = []
        for status in ['RETURNED', 'LOST', 'VOIDED']:
            copy = BookCopy.objects.create(copy_code=status, title='模拟结束记录', author='模拟',
                                           condition='LOST' if status == 'LOST' else 'GOOD')
            Loan.objects.create(copy=copy, student=self.student, borrowed_on=date(2000,1,1),
                due_on=date(2000,1,15), status=status,
                ended_at=datetime(2000,1,10,tzinfo=timezone.utc) if status != 'VOIDED' else None,
                return_condition='GOOD' if status == 'RETURNED' else None)
            ended.append(copy)
        student=query('students',{},self.account)['items'][0]
        self.assertEqual((student['active_loan_count'],student['has_overdue']),(0,False))
        copies={item['copy_id']:item for item in query('copies',{},self.account)['items']}
        for copy in ended:
            self.assertIsNone(copies[copy.pk]['current_loan_id'])
            self.assertEqual(copies[copy.pk]['unavailable_reasons'],['LOST'] if copy.condition == 'LOST' else [])
        for copy in ended:
            payload=dict(self.payload,copy_id=copy.pk)
            context=replace(self.context,request_id=str(uuid4()),expected_versions={
                f'COPY:{copy.pk}':1,f'STUDENT:{self.student.pk}':Student.objects.get(pk=self.student.pk).version})
            if copy.condition == 'LOST':self.assert_reject('COPY_UNAVAILABLE',payload,context)
            else:
                confirmation=query('borrow_form',payload,self.account)
                self.assertFalse(confirmation['student']['has_overdue'])
                self.assertTrue(confirmation['copy']['is_available'])
                self.borrow(payload,context)
        student=query('students',{},self.account)['items'][0]
        self.assertEqual((student['active_loan_count'],student['has_overdue']),(2,False))


class BorrowViewTests(BorrowFixture,TransactionTestCase):
    def setUp(self):
        super().setUp();self.client.force_login(self.account)

    def confirmation(self):
        return self.client.get('/loans',self.payload)

    def fields(self):
        parser=FormParser();parser.feed(self.confirmation().content.decode())
        return dict(parser.forms[0]['hidden'],operator_id=str(self.operator.pk))

    def test_actual_three_steps_confirmation_post_receipt_projection_and_logout(self):
        first=self.client.get('/loans')
        self.assertContains(first,f'?copy_id={self.copy.pk}')
        second=self.client.get('/loans',{'copy_id':self.copy.pk})
        self.assertContains(second,f'copy_id={self.copy.pk}&amp;student_id={self.student.pk}')
        form=self.fields();self.assertEqual(loads_object(form['expected_versions']),self.versions())
        response=self.client.post('/loans',form);self.assertEqual(response.status_code,303)
        receipt=self.client.get(response['Location']);self.assertContains(receipt,'借阅编号')
        self.assertEqual(self.client.post('/loans',form)['Location'],response['Location'])
        self.assertContains(self.client.get('/copies'),'不可借')
        self.client.post('/logout')
        for url in ['/loans',response['Location']]:self.assertEqual(self.client.get(url).status_code,302)
        self.assertEqual(self.client.post('/loans',form).status_code,302)

    def test_pagination_filters_preserve_copy_and_repeated_unknown_ids_rejected(self):
        Student.objects.bulk_create([Student(class_name='一班',student_no=str(i),name='模拟') for i in range(21)])
        response=self.client.get('/loans',{'copy_id':self.copy.pk,'class_name':'一班','page_size':'1'})
        self.assertContains(response,f'copy_id={self.copy.pk}')
        self.assertContains(response,'page=2')
        for path in ['/loans?copy_id=1&copy_id=1','/loans?copy_id=１','/loans?student_id=1','/loans?copy_id='+str(self.copy.pk)+'&student_id='+str(self.student.pk)+'&due_on=x']:
            self.assertEqual(self.client.get(path).status_code,400)

    def test_identity_csrf_unknown_dates_stale_and_exact_failure_form_retry(self):
        fields=self.fields()
        no_operator=dict(fields);no_operator.pop('operator_id')
        self.assertContains(self.client.post('/loans',no_operator),'OPERATOR_REQUIRED',status_code=400)
        self.assertEqual(Client(enforce_csrf_checks=True).post('/loans',fields).status_code,403)
        self.assertEqual(self.client.post('/loans',dict(fields,due_on='2000-01-01')).status_code,400)
        self.assertEqual(self.client.post('/loans',dict(fields,copy_id=' '+fields['copy_id'])).status_code,400)
        self.assertEqual(self.client.post('/loans',dict(fields,student_id='１')).status_code,400)
        self.assertEqual(self.client.post('/loans',dict(fields,copy_id=[fields['copy_id'],fields['copy_id']])).status_code,400)
        self.assertEqual(self.state()[:4],(0,0,0,0))
        with patch('loans.views.execute',side_effect=DomainError('BUSY','忙',status=503,retryable=True)):
            failure=self.client.post('/loans',fields)
        self.assertEqual(failure.status_code,503)
        parser=FormParser();parser.feed(failure.content.decode())
        retry=parser.forms[0]['hidden']
        self.assertEqual({k:v for k,v in retry.items() if k!='csrfmiddlewaretoken'}, {k:v for k,v in fields.items() if k!='csrfmiddlewaretoken'})
        self.assertEqual(self.client.post('/loans',retry).status_code,303)
        stale=dict(fields,request_id=str(uuid4()))
        self.assertContains(self.client.post('/loans',stale),'STALE_VERSION',status_code=409)

    def test_missing_operator_corrected_with_original_fields_and_real_csrf(self):
        client=Client(enforce_csrf_checks=True);client.force_login(self.account)
        parser=FormParser();parser.feed(client.get('/loans',self.payload).content.decode())
        original=parser.forms[0]['hidden']
        with patch('loans.views.query') as listing:
            response=client.post('/loans',original)
            listing.assert_not_called()
        self.assertContains(response,'请选择实际管理员',status_code=400)
        parser=FormParser();parser.feed(response.content.decode())
        corrected=parser.forms[0]['hidden']
        for key in ['copy_id','student_id','request_id','expected_versions']:
            self.assertEqual(corrected[key],original[key])
        corrected['operator_id']=str(self.operator.pk)
        with patch('loans.views.query') as listing:
            result=client.post('/loans',corrected)
            listing.assert_not_called()
        self.assertEqual(result.status_code,303)
        self.assertEqual(str(RequestReceipt.objects.get().request_id),original['request_id'])
        self.assertEqual(self.state()[:4],(1,1,2,1))

    def test_validation_messages_and_db_free_transient_retry_and_choice_fallback(self):
        from django.db import OperationalError
        from django.forms.models import ModelChoiceIterator
        from loans.views import failure
        fields=self.fields()
        response=self.client.post('/loans',dict(fields,copy_id='１',expected_versions='[]'))
        self.assertContains(response,'实体册编号：',status_code=400)
        self.assertContains(response,'ID必须为有界ASCII正整数',status_code=400)
        self.assertContains(response,'资源版本：',status_code=400)
        self.assertContains(response,'必须提供有效的 JSON 对象',status_code=400)
        request=RequestFactory().post('/loans',fields);request.user=self.account
        for code,status in [('BUSY',503),('INTERNAL_ERROR',500)]:
            with self.assertNumQueries(0),patch('loans.views.OperatorSelectionForm',side_effect=AssertionError('no choices')):
                response=failure(request,DomainError(code,'暂未完成',status=status))
            self.assertContains(response,'不要更换UUID重试',status_code=status)
            self.assertContains(response,'开始独立的新借出',status_code=status)
            self.assertContains(response,'新请求不能代替结果不确定的原号重试',status_code=status)
            parser=FormParser();parser.feed(response.content.decode())
            self.assertEqual({k:v for k,v in parser.forms[0]['hidden'].items() if k!='csrfmiddlewaretoken'},
                             {k:v for k,v in fields.items() if k!='csrfmiddlewaretoken'})
        with patch.object(ModelChoiceIterator,'__iter__',side_effect=OperationalError('choices unavailable')):
            response=failure(request,DomainError('OPERATOR_REQUIRED','请选择管理员'))
        self.assertContains(response,'暂无法加载管理员候选',status_code=400)
        parser=FormParser();parser.feed(response.content.decode())
        self.assertEqual({k:v for k,v in parser.forms[0]['hidden'].items() if k!='csrfmiddlewaretoken'},
                         {k:v for k,v in fields.items() if k!='csrfmiddlewaretoken'})

    def test_selection_and_confirmation_beijing_timestamp_and_condition_labels(self):
        instant=datetime(2026,12,11,16,1,2,tzinfo=timezone.utc)
        for condition,label in [('GOOD','完好'),('DAMAGED','破损'),('LOST','遗失')]:
            BookCopy.objects.filter(pk=self.copy.pk).update(condition=condition)
            with patch('library_core.queries.server_now',return_value=instant):
                selection=self.client.get('/loans');confirmation=self.confirmation()
            for response in [selection,confirmation]:
                self.assertContains(response,'2026-12-12 00:01:02（北京时间）')
                self.assertNotContains(response,'2026-12-11T16:01:02')
                self.assertContains(response,'册况：'+label)
        with patch('library_core.queries.server_now',return_value=instant):
            self.assertContains(self.client.get('/loans',{'copy_id':self.copy.pk}),
                                '2026-12-12 00:01:02（北京时间）')
        BookCopy.objects.filter(pk=self.copy.pk).update(condition='GOOD')
        self.borrow()
        for response in [self.client.get('/loans'),self.confirmation()]:
            self.assertContains(response,'已借出')
            self.assertContains(response,'册况：完好')
