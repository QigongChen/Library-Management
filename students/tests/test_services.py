from dataclasses import replace
from datetime import datetime, date, timezone
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import TransactionTestCase
from accounts.models import Operator
from accounts.operator_context import OperatorContext
from library_core.commands import execute
from library_core.errors import DomainError
from library_core.models import Operation, OperationResource, RequestReceipt
from library_core.queries import query
from library_core.serialization import loads_object
from students.models import Student


class StudentServicesTests(TransactionTestCase):
    databases = {'default', 'read'}

    def setUp(self):
        self.account = get_user_model().objects.create_user('students-shared')
        self.operator = Operator.objects.create(name='模拟管理员', student_no='007')
        self.context = OperatorContext(self.account, self.operator.pk, str(uuid4()), {})
        self.payload = {'class_name': ' 一班 ', 'student_no': ' 007 ', 'name': ' 模拟同名 '}

    def register(self, **changes):
        return execute('REGISTER_STUDENT', dict(self.payload, **changes), self.context)

    def counts(self):
        return tuple(model.objects.count() for model in (Student, Operation, OperationResource, RequestReceipt))

    def test_registration_snapshot_identity_and_original_input(self):
        instant = datetime(2026, 12, 10, 16, 1, tzinfo=timezone.utc)
        with patch('library_core.commands.server_now', return_value=instant):
            result = self.register()
        student = Student.objects.get()
        self.assertEqual((student.class_name, student.student_no, student.name, student.is_effective, student.version), ('一班', '007', '模拟同名', True, 1))
        operation = Operation.objects.get()
        self.assertEqual(loads_object(operation.input), self.payload)
        self.assertEqual(loads_object(operation.before_fields), {})
        self.assertEqual(loads_object(operation.after_fields), {f'STUDENT:{student.pk}': {'class_name': '一班', 'student_no': '007', 'name': '模拟同名', 'is_effective': True}})
        self.assertEqual((operation.kind, operation.operator_name, operation.operator_student_no, operation.occurred_at), ('REGISTER_STUDENT', '模拟管理员', '007', instant))
        self.assertEqual(result['versions'], {f'STUDENT:{student.pk}': 1})
        self.assertEqual(result['affected_ids'], {'copy_ids': [], 'student_ids': [student.pk], 'loan_ids': []})
        self.assertEqual(query('request_receipt', {'request_id': self.context.request_id}, self.account)['result'], result)
        self.assertEqual(self.counts(), (1, 1, 1, 1))

    def test_duplicate_ineffective_and_same_name_other_number_or_class(self):
        self.register()
        for effective in (True, False):
            Student.objects.update(is_effective=effective)
            self.context = replace(self.context, request_id=str(uuid4()))
            with self.assertRaises(DomainError) as error:
                self.register()
            self.assertEqual((error.exception.code, error.exception.status), ('INVALID_INPUT', 409))
            self.assertIn('student_no', error.exception.field_errors)
        self.register(student_no='7')
        self.context = replace(self.context, request_id=str(uuid4()))
        self.register(class_name='二班')
        self.assertEqual(self.counts(), (3, 3, 3, 3))

    def test_validation_lengths_types_trim_and_unknown(self):
        for field, maximum in [('class_name', 64), ('student_no', 32), ('name', 100)]:
            for value in ['', ' \t\n', '字' * (maximum + 1), None, True, 7, [], {}]:
                with self.subTest(field=field, value=value), self.assertRaises(DomainError) as error:
                    self.register(**{field: value})
                self.assertEqual(error.exception.status, 400)
                self.assertIn(field, error.exception.field_errors)
        with self.assertRaises(DomainError):
            self.register(extra='x')
        self.assertEqual(self.counts(), (0, 0, 0, 0))
        self.register(class_name=' '+'班'*64+' ', student_no=' '+'0'*32+' ', name=' '+'名'*100+' ')
        student = Student.objects.get()
        self.assertEqual((len(student.class_name), len(student.student_no), len(student.name)), (64, 32, 100))

    def test_idempotency_conflicting_operator_versions_payload_and_empty_versions(self):
        result = self.register()
        self.assertEqual(self.register(), result)
        second = Operator.objects.create(name='模拟乙', student_no='008')
        for context, payload in [(self.context, dict(self.payload, name='不同')), (replace(self.context, operator_id=second.pk), self.payload), (replace(self.context, expected_versions={'STUDENT:1': 1}), self.payload)]:
            with self.assertRaises(DomainError) as error:
                execute('REGISTER_STUDENT', payload, context)
            self.assertEqual(error.exception.code, 'IDEMPOTENCY_CONFLICT')
        with self.assertRaises(DomainError) as error:
            execute('REGISTER_STUDENT', self.payload, replace(self.context, request_id=str(uuid4()), expected_versions={'STUDENT:1': 1}))
        self.assertEqual((error.exception.status, list(error.exception.field_errors)),
                         (400, ['same_entity_ack']))
        self.assertEqual(self.counts(), (1, 1, 1, 1))

    def test_direct_identity_rejected(self):
        for context, code in [(replace(self.context, account=AnonymousUser()), 'AUTH_REQUIRED'), (replace(self.context, operator_id=None), 'OPERATOR_REQUIRED')]:
            with self.assertRaises(DomainError) as error:
                execute('REGISTER_STUDENT', self.payload, context)
            self.assertEqual(error.exception.code, code)
        Operator.objects.update(active=False)
        with self.assertRaises(DomainError):
            self.register()
        self.assertEqual(self.counts(), (0, 0, 0, 0))

    def test_faults_rollback_at_each_write_and_same_uuid_retry(self):
        for target in ['students.policies.Student.objects', 'library_core.commands.Operation.objects', 'library_core.commands.OperationResource.objects', 'library_core.commands.RequestReceipt.objects']:
            with patch(target) as manager:
                manager.using.return_value.filter.return_value.exists.return_value = False
                manager.using.return_value.filter.return_value.first.return_value = None
                manager.using.return_value.create.side_effect = RuntimeError('injected')
                manager.using.return_value.bulk_create.side_effect = RuntimeError('injected')
                with self.assertLogs('library_core.commands', level='ERROR'), self.assertRaises(DomainError) as error:
                    self.register()
                self.assertEqual(error.exception.code, 'INTERNAL_ERROR')
            self.assertEqual(self.counts(), (0, 0, 0, 0))
        self.register()
        self.assertEqual(self.counts(), (1, 1, 1, 1))

    def test_filters_effective_projection_literal_substrings_and_envelope(self):
        students = [Student.objects.create(class_name=cl, student_no=no, name=name, is_effective=effective) for cl,no,name,effective in [('一班','007','同名%',True),('一班','7','同名甲',True),('二班','007','同名%',True),('一班','008','失效',False)]]
        result = query('students', {}, self.account)
        self.assertEqual(set(result), {'as_of', 'today', 'items', 'total', 'page', 'page_size'})
        self.assertEqual([i['student_id'] for i in result['items']], [s.pk for s in reversed(students[:3])])
        self.assertEqual(set(result['items'][0]), {'student_id', 'class_name', 'student_no', 'name', 'version', 'active_loan_count', 'has_overdue', 'active_due_dates', 'overdue_due_dates', 'borrow_block_code', 'borrow_eligibility_message'})
        self.assertTrue(all(i['active_loan_count'] == 0 and i['has_overdue'] is False for i in result['items']))
        self.assertEqual(query('students', {'class_name':' 一班 ','student_no':'007','name':'%'}, self.account)['total'], 1)
        self.assertEqual(query('students', {'name':'%'}, self.account)['total'], 2)
        self.assertEqual(query('students', {'class_name':'一班','name':'失效'}, self.account)['total'], 0)

    def test_pagination_and_invalid_filters(self):
        Student.objects.bulk_create([Student(class_name='班', student_no=str(i), name='模拟') for i in range(105)])
        self.assertEqual(len(query('students', {}, self.account)['items']), 20)
        result = query('students', {'page': '2', 'page_size':'200'}, self.account)
        self.assertEqual((result['total'], result['page_size'], len(result['items'])), (105, 100, 5))
        self.assertEqual(query('students', {'page':999}, self.account)['items'], [])
        for filters in [{'unknown':''},{'page':0},{'page':True},{'page_size':'-1'},{'page':'１'},{'name':None},{'class_name':'x'*65},{'page':'9'*5000}]:
            with self.subTest(filters=filters), self.assertRaises(DomainError) as error:
                query('students', filters, self.account)
            self.assertEqual(error.exception.status, 400)

    def test_actual_query_loan_projection_uses_beijing_today_and_active_only(self):
        student = Student.objects.create(class_name='班', student_no='007', name='模拟')
        loans = [{'student_id':student.pk, 'status':status, 'due_on':due} for status,due in [('ACTIVE',date(2026,12,11)),('ACTIVE',date(2026,12,12)),('RETURNED',date(2026,12,1)),('LOST',date(2026,12,1)),('VOIDED',date(2026,12,1))]]
        with patch('students.policies.loan_projection_source', return_value=loans) as source:
            with patch('library_core.queries.server_now', return_value=datetime(2026,12,11,15,59,tzinfo=timezone.utc)):
                item = query('students', {}, self.account)['items'][0]
                self.assertEqual((item['active_loan_count'],item['has_overdue']), (2, False))
            with patch('library_core.queries.server_now', return_value=datetime(2026,12,11,16,0,tzinfo=timezone.utc)):
                item = query('students', {}, self.account)['items'][0]
                self.assertEqual((item['active_loan_count'],item['has_overdue']), (2, True))
            source.assert_called_with([student.pk], date(2026,12,12))
