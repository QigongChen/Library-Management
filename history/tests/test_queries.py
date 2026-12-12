from datetime import datetime, timezone
from django.test import TransactionTestCase
from django.contrib.auth import get_user_model
from accounts.models import Operator
from catalog.models import BookCopy
from students.models import Student
from library_core.models import Operation, OperationResource, UndoRecord
from library_core.queries import query
from library_core.serialization import dumps
from library_core.errors import DomainError

class HistoryFixture:
    databases = {'default', 'read'}

    def setUp(self):
        self.account = get_user_model().objects.create_user(username='shared', password='example')
        self.operator = Operator.objects.create(name='管理员', student_no='009')
        self.copy = BookCopy.objects.create(copy_code='001', title='星空', author='作者')
        self.student = Student.objects.create(class_name='一班', student_no='007', name='林')

    def operation(self, kind='BORROW', before=None, after=None, copy=None, student=None):
        op = Operation.objects.create(kind=kind, account=self.account, operator=self.operator,
            operator_name='管理员', operator_student_no='009', occurred_at=datetime(2026,12,1,tzinfo=timezone.utc),
            input=dumps({'note':'<script>alert(1)</script>'}), before_fields=dumps(before or {}), after_fields=dumps(after or {}))
        for kind, obj in [('COPY', copy or self.copy), ('STUDENT', student or self.student)]:
            OperationResource.objects.create(operation=op, resource_type=kind, resource_id=obj.pk)
        return op


class HistoryTests(HistoryFixture, TransactionTestCase):
    def test_filters_and_inactive(self):
        self.operation()
        second = Student.objects.create(class_name='二班', student_no='007', name='林')
        other = BookCopy.objects.create(copy_code='010', title='星空', author='作者')
        self.operation(copy=other, student=second)
        self.assertEqual(query('history', {'name':'林'}, self.account)['total'], 2)
        self.assertEqual(query('history', {'class_name':'一班','student_no':'007'}, self.account)['total'], 1)
        self.assertEqual(query('history', {'title':'星空'}, self.account)['total'], 2)
        self.assertEqual(query('history', {'copy_code':'001'}, self.account)['total'], 1)
        self.assertEqual(query('history', {'copy_code':'001','class_name':'二班','student_no':'007'}, self.account)['total'], 0)
        self.student.is_effective=False
        self.student.save()
        self.assertEqual(query('history', {'copy_code':'001'}, self.account)['items'][0]['current_student']['student_no'], '007')

    def test_pagination_validation(self):
        for _ in range(21): self.operation()
        self.assertEqual(query('history', {'name':' ', 'copy_code':''}, self.account)['total'], 21)
        self.assertEqual(query('history', {'page_size':101}, self.account)['page_size'],100)
        first=query('history', {}, self.account)
        second=query('history', {'page':2}, self.account)
        self.assertEqual((len(first['items']),len(second['items']),first['total']), (20,1,21))
        self.assertGreater(first['items'][-1]['operation_id'],second['items'][0]['operation_id'])
        self.assertEqual(query('history', {'page':3}, self.account)['items'], [])
        for filters in ({'bad':1},{'page':0},{'page':True},{'page_size':'x'}):
            with self.assertRaises(DomainError): query('history',filters,self.account)

    def test_immutable_history_and_undo(self):
        self.operation(after={'LOAN:1':{'borrowed_on':'2026-12-01','due_on':'2026-12-15','status':'ACTIVE','ended_at':None}})
        renew=self.operation('RENEW', {'LOAN:1':{'due_on':'2026-12-15'}}, {'LOAN:1':{'due_on':'2026-12-22'}})
        undo=self.operation('UNDO', after={'LOAN:1':{'due_on':'2026-12-15'}})
        UndoRecord.objects.create(target_operation=renew,undo_operation=undo,reason='录入错误',account=self.account,operator=self.operator,operator_name='管理员',operator_student_no='009',occurred_at=undo.occurred_at)
        from loans.models import Loan
        loan=Loan.objects.create(pk=1,copy=self.copy,student=self.student,borrowed_on='2026-12-01',due_on='2026-12-15')
        self.assertEqual(query('loans',{},self.account)['items'][0]['due_on'],'2026-12-15')
        item=query('history',{},self.account)['items'][1]
        self.assertEqual(item['before_fields'], {'LOAN:1':{'due_on':'2026-12-15'}})
        self.assertEqual(item['after_fields'], {'LOAN:1':{'due_on':'2026-12-22'}})
        self.assertEqual(item['operator_student_no'], '009')
        self.assertEqual(item['account_name'], 'shared')
        self.assertEqual(item['undo_record']['operator_name'], '管理员')
        self.assertEqual(item['undo_record']['occurred_at'], '2026-12-01T08:00:00+08:00')
        self.assertEqual((item['borrowed_on'],item['before_due_on'],item['due_on']),('2026-12-01','2026-12-15','2026-12-22'))
        self.assertTrue(item['is_undone'])
        self.assertEqual(item['undo_record']['reason'],'录入错误')
        self.assertIsNone(item['returned_on'])
        undo_item=query('history',{},self.account)['items'][0]
        self.assertEqual((undo_item['kind'],undo_item['before_due_on'],undo_item['due_on']),('UNDO','2026-12-22','2026-12-15'))
        self.assertFalse(undo_item['is_undone'])

    def test_end_facts_use_beijing(self):
        expected = {}
        for kind, status, condition, note in [('RETURN','RETURNED','DAMAGED','封面破损'),('RETURN','RETURNED','GOOD',None),('MARK_LOST','LOST',None,'遗失说明')]:
            op = self.operation(kind, before={'LOAN:1':{'due_on':'2026-12-22'}}, after={'LOAN:1':{'status':status,'ended_at':'2026-12-22T16:01:00+00:00','return_condition':condition,'damage_note':note}})
            expected[op.pk] = (status, '2026-12-23' if kind == 'RETURN' else None, condition, note)
        for item in query('history',{},self.account)['items']:
            self.assertTrue(item['was_overdue'])
            self.assertEqual((item['end_method'],item['returned_on'],item['return_condition'],item['damage_note']),expected[item['operation_id']])

    def test_replay_across_pages_and_unrelated_resources(self):
        borrow = self.operation(after={'LOAN:1':{'borrowed_on':'2026-12-01','due_on':'2026-12-15'}})
        self.operation('RENEW',before={'LOAN:1':{'due_on':'2026-12-15'}},after={'LOAN:1':{'due_on':'2026-12-22'}})
        other = BookCopy.objects.create(copy_code='099',title='其他',author='作者')
        self.operation(copy=other, after={'LOAN:2':{'due_on':'2027-01-01'}})
        newest = query('history', {'copy_code':'001','page_size':1}, self.account)['items'][0]
        oldest = query('history', {'copy_code':'001','page_size':1,'page':2}, self.account)['items'][0]
        self.assertEqual(newest['borrowed_on'], '2026-12-01')
        self.assertEqual(newest['due_on'], '2026-12-22')
        self.assertEqual(oldest['operation_id'],borrow.pk)
        self.assertEqual(oldest['due_on'],'2026-12-15')

    def test_query_does_not_write(self):
        from django.db import connections
        self.operation()
        def reject_write(execute, sql, params, many, context):
            if sql.lstrip().split()[0].upper() in {'INSERT','UPDATE','DELETE','REPLACE'}:
                raise AssertionError(sql)
            return execute(sql,params,many,context)
        with connections['default'].execute_wrapper(reject_write), connections['read'].execute_wrapper(reject_write):
            query('history', {}, self.account)
