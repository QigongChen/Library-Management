"""Story 3.4: undoing a registration and re-registering the same entity.

Chains are built with the real REGISTER_*/BORROW/UNDO commands so every version,
snapshot and resource relation is the one the product writes. Only the case the
matrix frames as "a live loan with no operation behind it" builds a Loan row
directly, because no command can produce it.
"""
from datetime import date, datetime, timezone

from django.test import TransactionTestCase

from catalog.models import BookCopy
from library_core.errors import DomainError
from library_core.models import Operation, UndoRecord
from library_core.queries import query
from library_core.serialization import loads_object
from loans.models import Loan
from students.models import Student
from .test_undo_command import UndoFixture


class RegistrationUndoTests(UndoFixture, TransactionTestCase):
    # --------------------------------------------------------------- fixtures
    def register_copy(self, code='007', title='旧书名', author='旧作者', day=date(2026, 12, 1)):
        return self.command('REGISTER_COPY', {'copy_code': code, 'title': title, 'author': author},
                            {}, day)['operation_id']

    def register_student(self, no='007', name='旧姓名', class_name='一班', day=date(2026, 12, 1)):
        return self.command('REGISTER_STUDENT',
                            {'class_name': class_name, 'student_no': no, 'name': name},
                            {}, day)['operation_id']

    def reregister_copy(self, copy, *, title, author, day=date(2026, 12, 2)):
        payload = {'copy_code': copy.copy_code, 'title': title, 'author': author,
                   'same_entity_ack': True}
        return self.command('REGISTER_COPY', payload, self.versions(copy.pk), day)

    def reregister_student(self, student, *, name, day=date(2026, 12, 2)):
        payload = {'class_name': student.class_name, 'student_no': student.student_no,
                   'name': name, 'same_entity_ack': True}
        return self.command('REGISTER_STUDENT', payload, self.versions(student_id=student.pk), day)

    # ------------------------------------------------------------------ tests
    def test_ac341_registration_undo_archives_the_row_and_keeps_its_history(self):
        operation = self.register_copy()
        copy = BookCopy.objects.get()
        preview = self.preview(operation)
        self.assertTrue(preview['can_undo'])
        self.assertEqual((preview['kind'], preview['copy_id'], preview['student_id']),
                         ('REGISTER_COPY', copy.pk, None))
        self.assertEqual(preview['versions'], {f'COPY:{copy.pk}': 1})
        self.assertEqual(preview['resources'][f'COPY:{copy.pk}'],
                         dict(copy_code='007', title='旧书名', condition='GOOD', is_effective=True))

        result = self.undo_target(operation, reason='册号录错')
        self.assertEqual(result['message'], f'已撤销操作 #{operation}（图书建档）：册号录错')
        self.assertEqual(result['versions'], {f'COPY:{copy.pk}': 2})
        copy.refresh_from_db()
        self.assertEqual((copy.is_effective, copy.version, copy.copy_code, copy.title, copy.author),
                         (False, 2, '007', '旧书名', '旧作者'))
        self.assertEqual(BookCopy.objects.count(), 1)
        self.assertEqual(query('copies', {}, self.account)['items'], [])
        undo = Operation.objects.get(pk=result['operation_id'])
        self.assertEqual(loads_object(undo.before_fields),
                         {f'COPY:{copy.pk}': {'is_effective': True}})
        self.assertEqual(loads_object(undo.after_fields),
                         {f'COPY:{copy.pk}': {'is_effective': False}})
        # The reason and the operator stay readable, and the row stays archived.
        item = next(entry for entry in self.history_listing(
            date(2026, 12, 3), copy_code='007')['items'] if entry['operation_id'] == operation)
        self.assertEqual((item['operator_name'], item['operator_student_no']), ('撤销管理员', '009'))
        self.assertEqual(item['after_fields'][f'COPY:{copy.pk}']['title'], '旧书名')
        self.assertEqual(item['undo_record']['reason'], '册号录错')
        self.assertEqual(self.preview(operation)['cannot_undo_code'], 'ALREADY_UNDONE')

    def test_ac341_a_live_borrow_blocks_the_registration_undo(self):
        operation = self.register_copy()
        copy = BookCopy.objects.get()
        student = self.student()
        borrow, _ = self.borrow_copy(copy, student, day=date(2026, 12, 1))
        preview = self.preview(operation)
        self.assertFalse(preview['can_undo'])
        self.assertEqual(preview['cannot_undo_code'], 'BLOCKED')
        self.assertEqual([item['operation_id'] for item in preview['blocking_operations']], [borrow])
        error = self.reject('DEPENDENCY_EXISTS', operation, status=409)
        self.assertEqual(error.blocking_operation_ids, [borrow])
        self.assertIn('先逐笔撤销', error.message)
        copy.refresh_from_db()
        self.assertEqual((copy.is_effective, copy.version), (True, 2))
        self.assertEqual(UndoRecord.objects.count(), 0)

    def test_a_live_loan_without_an_operation_is_an_effective_reference(self):
        operation = self.register_student()
        student = Student.objects.get()
        Loan.objects.create(copy=self.copy(code='008'), student=student, borrowed_on=date(2026, 11, 20),
                            due_on=date(2026, 12, 4), status='RETURNED',
                            ended_at=datetime(2026, 12, 3, tzinfo=timezone.utc), return_condition='GOOD')
        preview = self.preview(operation)
        self.assertEqual(preview['cannot_undo_code'], 'VIOLATES_RULES')
        self.assertEqual([item['code'] for item in preview['violations']], ['EFFECTIVE_REFERENCE'])
        error = self.reject('DEPENDENCY_EXISTS', operation, status=409)
        self.assertIn('未撤销的借阅', error.message)
        student.refresh_from_db()
        self.assertEqual((student.is_effective, student.version), (True, 1))

    def test_ac343_undo_of_a_reregistration_restores_the_previous_fields(self):
        first = self.register_copy()
        copy = BookCopy.objects.get()
        self.undo_target(first, reason='作者录错')
        copy.refresh_from_db()
        self.assertEqual((copy.is_effective, copy.version), (False, 2))

        result = self.reregister_copy(copy, title='新书名', author='新作者')
        second = result['operation_id']
        self.assertEqual(result['versions'], {f'COPY:{copy.pk}': 3})
        self.assertEqual(result['message'], '实体册重新登记成功。')
        copy.refresh_from_db()
        self.assertEqual((copy.is_effective, copy.version, copy.title, copy.author),
                         (True, 3, '新书名', '新作者'))
        self.assertTrue(self.preview(second)['can_undo'])

        undone = self.undo_target(second, reason='作者仍然错')
        copy.refresh_from_db()
        self.assertEqual((copy.is_effective, copy.version, copy.title, copy.author),
                         (False, 4, '旧书名', '旧作者'))
        self.assertEqual(undone['versions'], {f'COPY:{copy.pk}': 4})
        undo = Operation.objects.get(pk=undone['operation_id'])
        self.assertEqual(loads_object(undo.before_fields),
                         {f'COPY:{copy.pk}': {'is_effective': True, 'title': '新书名', 'author': '新作者'}})
        self.assertEqual(loads_object(undo.after_fields),
                         {f'COPY:{copy.pk}': {'is_effective': False, 'title': '旧书名', 'author': '旧作者'}})
        self.assertEqual(BookCopy.objects.count(), 1)
        self.assertEqual(UndoRecord.objects.count(), 2)
        self.reject('ALREADY_UNDONE', second, status=409)

    def test_ac344_student_reregistration_keeps_the_key_and_the_old_name_in_history(self):
        other = self.student(no='007', name='二班同学', class_name='二班')
        first = self.register_student()
        student = Student.objects.get(class_name='一班', student_no='007')
        self.undo_target(first)
        student.refresh_from_db()
        self.assertEqual((student.is_effective, student.version), (False, 2))

        result = self.reregister_student(student, name='改好的姓名')
        student.refresh_from_db()
        self.assertEqual((student.class_name, student.student_no, student.name,
                          student.is_effective, student.version),
                         ('一班', '007', '改好的姓名', True, 3))
        self.assertEqual(result['message'], '学生重新登记成功。')
        other.refresh_from_db()
        self.assertEqual((other.name, other.is_effective, other.version), ('二班同学', True, 1))
        self.assertEqual(Student.objects.count(), 2)
        # The old name is immutable history, not a lost fact.
        item = next(entry for entry in self.history_listing(
            date(2026, 12, 3), class_name='一班', student_no='007')['items']
            if entry['operation_id'] == first)
        self.assertEqual(item['after_fields'][f'STUDENT:{student.pk}']['name'], '旧姓名')
        operation = Operation.objects.get(kind='REGISTER_STUDENT', pk=result['operation_id'])
        self.assertEqual(loads_object(operation.input)['same_entity_ack'], True)

    def test_ac343_undo_of_a_student_reregistration_restores_the_previous_name(self):
        first = self.register_student()
        student = Student.objects.get(class_name='一班', student_no='007')
        self.undo_target(first, reason='姓名录错')
        student.refresh_from_db()
        result = self.reregister_student(student, name='新姓名')
        second = result['operation_id']
        self.assertEqual(result['versions'], {f'STUDENT:{student.pk}': 3})
        student.refresh_from_db()
        self.assertEqual((student.is_effective, student.version, student.name), (True, 3, '新姓名'))

        undone = self.undo_target(second, reason='姓名仍然错')
        student.refresh_from_db()
        self.assertEqual((student.is_effective, student.version, student.name),
                         (False, 4, '旧姓名'))
        self.assertEqual(undone['versions'], {f'STUDENT:{student.pk}': 4})
        undo = Operation.objects.get(pk=undone['operation_id'])
        self.assertEqual(loads_object(undo.before_fields),
                         {f'STUDENT:{student.pk}': {'is_effective': True, 'name': '新姓名'}})
        self.assertEqual(loads_object(undo.after_fields),
                         {f'STUDENT:{student.pk}': {'is_effective': False, 'name': '旧姓名'}})
        self.assertEqual(Student.objects.count(), 1)

    def test_undo_confirm_page_marks_archived_resources(self):
        from django.test import Client
        archived = self.register_copy()
        live = self.command('REGISTER_COPY',
                            {'copy_code': '008', 'title': '在册书', 'author': '作者'},
                            {}, date(2026, 12, 1))['operation_id']
        self.undo_target(archived, reason='册号录错')
        client = Client()
        client.force_login(self.account)
        archived_page = client.get(f'/operations/{archived}/undo')
        self.assertEqual(archived_page.status_code, 200)
        self.assertContains(archived_page, '（已失效）')
        live_page = client.get(f'/operations/{live}/undo')
        self.assertEqual(live_page.status_code, 200)
        self.assertNotContains(live_page, '（已失效）')

    def test_ac348_a_voided_borrow_is_judged_again_on_the_day_it_is_redone(self):
        copy, student = self.copy(), self.student()
        borrow, loan_id = self.borrow_copy(copy, student, day=date(2026, 12, 1))
        self.assertEqual(Loan.objects.get(pk=loan_id).due_on, date(2026, 12, 15))
        self.undo_target(borrow, reason='借错学生', day=date(2026, 12, 2))
        self.assertEqual(Loan.objects.get(pk=loan_id).status, 'VOIDED')
        fresh = self.versions(copy.pk, student.pk)
        with self.assertRaises(DomainError) as caught:
            self.command('BORROW', {'copy_id': copy.pk, 'student_id': student.pk,
                                    'borrowed_on': '2026-12-11'}, fresh, date(2026, 12, 11))
        self.assertEqual((caught.exception.code, caught.exception.status), ('INVALID_INPUT', 400))
        self.assertFalse(Loan.objects.filter(status='ACTIVE').exists())

        result = self.command('BORROW', {'copy_id': copy.pk, 'student_id': student.pk},
                              fresh, date(2026, 12, 11))
        loan = Loan.objects.get(pk=result['affected_ids']['loan_ids'][0])
        self.assertEqual((loan.borrowed_on, loan.due_on, loan.status),
                         (date(2026, 12, 11), date(2026, 12, 25), 'ACTIVE'))
        self.assertEqual(loads_object(Operation.objects.get(pk=result['operation_id']).input),
                         {'copy_id': copy.pk, 'student_id': student.pk})
        self.assertEqual(Loan.objects.get(pk=loan_id).status, 'VOIDED')
        self.assertEqual(Loan.objects.count(), 2)
