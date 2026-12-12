from dataclasses import replace
from datetime import datetime, timezone
from unittest.mock import patch
from uuid import uuid4
import json
import sqlite3
import threading
import time

from django.db import connections
from django.db.models.query import QuerySet
from django.test import TransactionTestCase
from catalog.models import BookCopy
from students.models import Student
from loans.models import Loan
from loans.commands import Borrow
from library_core.commands import execute
from library_core.errors import DomainError
from library_core.models import RequestReceipt, Operation, OperationResource
from library_core.queries import query
from .test_borrow import BorrowFixture


class BorrowConcurrencyTests(BorrowFixture, TransactionTestCase):
    def race(self, same_copy, gated, distinct_student=False):
        if not same_copy:self.existing()
        second_copy=self.copy if same_copy else BookCopy.objects.create(copy_code='second',title='模拟乙',author='模拟')
        second_student=Student.objects.create(class_name='一班',student_no='008',name='模拟乙') if distinct_student else self.student
        payloads=[self.payload,dict(self.payload,copy_id=second_copy.pk,student_id=second_student.pk)]
        v2={f'COPY:{second_copy.pk}':2 if same_copy and gated else 1,
            f'STUDENT:{second_student.pk}':2 if gated and not distinct_student else 1}
        contexts=[self.context,replace(self.context,request_id=str(uuid4()),expected_versions=v2)]
        entered=threading.Event();waiting=threading.Event();barrier=threading.Barrier(2)
        responses=[None,None];failures=[];ids=[];order=[]
        original=Borrow.apply
        def controlled(policy,payload,versions,identity):
            if gated and threading.current_thread().name=='first':
                order.append('first_locked');entered.set()
                if not waiting.wait(5):raise RuntimeError('second did not start')
                time.sleep(.15)
            elif gated:order.append('second_locked')
            return original(policy,payload,versions,identity)
        def worker(index):
            try:
                connections['default'].ensure_connection();ids.append(id(connections['default'].connection))
                if gated and index==1:
                    if not entered.wait(5):raise RuntimeError('first did not lock')
                    order.append('second_start');waiting.set()
                if not gated:barrier.wait(5)
                try:responses[index]={'status':303,'result':execute('BORROW',payloads[index],contexts[index])}
                except DomainError as error:responses[index]={'status':error.status,'error':error.code}
            except Exception as error:failures.append(str(error))
            finally:connections.close_all()
        instant=datetime(2026,12,12,1,tzinfo=timezone.utc)
        with patch.object(Borrow,'apply',controlled),patch('library_core.commands.server_now',return_value=instant):
            threads=[threading.Thread(target=worker,args=(i,),name=['first','second'][i]) for i in range(2)]
            for t in threads:t.start()
            for t in threads:t.join(12);self.assertFalse(t.is_alive())
        self.assertFalse(failures);self.assertEqual(len(set(ids)),2)
        self.assertEqual(sum(r['status']==303 for r in responses),1)
        loser=next(r for r in responses if r['status']!=303)
        expected='COPY_UNAVAILABLE' if same_copy else 'LIMIT_REACHED'
        self.assertIn(loser['error'],[expected] if gated else ['STALE_VERSION','BUSY'])
        self.assertEqual(Loan.objects.filter(student_id__in=[self.student.pk,second_student.pk],status='ACTIVE').count(),1 if same_copy else 2)
        if same_copy:self.assertEqual(Loan.objects.filter(copy=self.copy,status='ACTIVE').count(),1)
        self.assertEqual(Operation.objects.count(),1)
        self.assertEqual(OperationResource.objects.count(),2)
        winner=next(i for i,r in enumerate(responses) if r['status']==303)
        self.assertEqual(set(OperationResource.objects.values_list('resource_type','resource_id')),
                         {('COPY',payloads[winner]['copy_id']),('STUDENT',payloads[winner]['student_id'])})
        self.assertEqual(RequestReceipt.objects.count(),1)
        if gated:self.assertEqual(order,['first_locked','second_start','second_locked'])
        print('BORROW_RACE '+json.dumps({'same_copy':same_copy,'gated':gated,'distinct_student':distinct_student,'clock':instant.isoformat(),
            'inputs':payloads,'versions':[dict(c.expected_versions) for c in contexts],'order':order,'responses':responses,
            'final_active':list(Loan.objects.values('copy_id','student_id','status')),'final_versions':self.versions()},ensure_ascii=False))
        # Current versions independently prove the domain refusal following a normal stale race.
        loser_index=next(i for i,r in enumerate(responses) if r['status']!=303)
        loser_payload=payloads[loser_index]
        loser_copy=BookCopy.objects.get(pk=loser_payload['copy_id'])
        self.assert_reject(expected,loser_payload,replace(contexts[loser_index],request_id=str(uuid4()),expected_versions={
            f'COPY:{loser_copy.pk}':loser_copy.version,
            f"STUDENT:{loser_payload['student_id']}":Student.objects.get(pk=loser_payload['student_id']).version}))

    def test_same_copy_race(self):self.race(True,False)
    def test_distinct_students_same_copy_race(self):self.race(True,False,True)
    def test_distinct_students_same_copy_waiter_domain_refusal(self):self.race(True,True,True)
    def test_last_slot_race(self):self.race(False,False)
    def test_same_copy_waiter_enters_domain_with_predicted_current_versions(self):self.race(True,True)
    def test_last_slot_waiter_enters_domain_with_predicted_current_versions(self):self.race(False,True)

    def test_locked_database_busy_then_same_uuid_retry(self):
        holder=sqlite3.connect(connections['default'].settings_dict['NAME'],timeout=0)
        try:
            holder.execute('BEGIN IMMEDIATE')
            self.assert_reject('BUSY')
        finally:holder.rollback();holder.close()
        self.borrow();self.assertEqual(Loan.objects.count(),1)

    def test_commit_busy_rolls_back_everything_then_same_uuid_retry(self):
        reader=sqlite3.connect(connections['default'].settings_dict['NAME'],timeout=0)
        observed=[];original=RequestReceipt.save
        def saved(receipt,*args,**kwargs):
            result=original(receipt,*args,**kwargs);observed.append(self.state()[:4]);return result
        try:
            reader.execute('BEGIN DEFERRED');reader.execute('SELECT count(*) FROM loans_loan').fetchone()
            with patch.object(RequestReceipt,'save',saved):self.assert_reject('BUSY')
            self.assertEqual(observed,[(1,1,2,1)])
        finally:reader.rollback();reader.close()
        self.borrow();self.assertEqual(self.state()[:4],(1,1,2,1))

    def test_confirmation_keeps_copy_student_and_versions_in_one_snapshot(self):
        ready=threading.Event();finished=threading.Event();failures=[];threads=[]
        path=connections['default'].settings_dict['NAME']
        original=QuerySet.first
        def writer():
            db=sqlite3.connect(path,timeout=5)
            try:
                db.execute('BEGIN IMMEDIATE')
                db.execute('UPDATE catalog_bookcopy SET version=version+1')
                db.execute('UPDATE students_student SET version=version+1')
                ready.set();db.commit()
            except Exception as error:failures.append(str(error))
            finally:db.close();finished.set()
        def first(qs):
            value=original(qs)
            if qs.model is BookCopy and qs.db=='read':
                thread=threading.Thread(target=writer);threads.append(thread);thread.start()
                self.assertTrue(ready.wait(3));self.assertFalse(finished.is_set())
            return value
        with patch.object(QuerySet,'first',first):result=query('borrow_form',self.payload,self.account)
        for thread in threads:thread.join(6);self.assertFalse(thread.is_alive())
        self.assertFalse(failures)
        self.assertEqual(result['versions'],{f'COPY:{self.copy.pk}':1,f'STUDENT:{self.student.pk}':1})
        self.assertEqual((result['copy']['version'],result['student']['version']),(1,1))
        self.assertEqual(self.versions(),{f'COPY:{self.copy.pk}':2,f'STUDENT:{self.student.pk}':2})
