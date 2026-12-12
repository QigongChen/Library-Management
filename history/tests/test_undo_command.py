"""Story 3.3: the UNDO command, exercised through the real product commands.

Chains are built with BORROW/RENEW/RETURN/MARK_LOST/REPAIR so every snapshot,
version bump and dependency relation is the one the product writes. Only the
cases the I/O matrix frames as "current rows changed outside the write path"
(a third ACTIVE loan for the same student, a copy returned to the shelf by hand,
a deactivated resource) add rows through the ORM, because no command can.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.models import Session
from django.db import connections
from django.test import Client, TransactionTestCase
from django.utils import timezone as django_timezone

from accounts.models import Operator
from accounts.operator_context import OperatorContext
from accounts.tests.test_auth import FormParser
from catalog.models import BookCopy
from library_core.commands import execute
from library_core.errors import DomainError
from library_core.models import Operation, OperationResource, RequestReceipt, UndoRecord
from library_core.queries import query
from library_core.serialization import dumps, loads_object
from loans.models import Loan
from students.models import Student


def instant(day):
    """The UTC instant whose Beijing business date is ``day``."""
    return datetime.combine(day, time(3), tzinfo=timezone.utc)


DEFAULT_OPERATOR = object()


class UndoFixture:
    databases = {'default', 'read'}

    def setUp(self):
        self.account = get_user_model().objects.create_user('undo-shared')
        self.operator = Operator.objects.create(name='撤销管理员', student_no='009')

    # ---------------------------------------------------------------- fixtures
    def copy(self, code='007', title='模拟图书'):
        return BookCopy.objects.create(copy_code=code, title=title, author='作者')

    def student(self, no='007', name='模拟学生', class_name='一班'):
        return Student.objects.create(class_name=class_name, student_no=no, name=name)

    def versions(self, copy_id=None, student_id=None, loan_id=None):
        versions = {}
        if copy_id is not None:
            versions[f'COPY:{copy_id}'] = BookCopy.objects.get(pk=copy_id).version
        if student_id is not None:
            versions[f'STUDENT:{student_id}'] = Student.objects.get(pk=student_id).version
        if loan_id is not None:
            versions[f'LOAN:{loan_id}'] = Loan.objects.get(pk=loan_id).version
        return versions

    def target_versions(self, operation_id):
        operation = Operation.objects.get(pk=operation_id)
        resources = {relation.resource_type: relation.resource_id
                     for relation in operation.resources.all()}
        return self.versions(resources.get('COPY'), resources.get('STUDENT'),
                             self.loan_id(operation))

    @staticmethod
    def loan_id(operation):
        for text in (operation.after_fields, operation.before_fields):
            for key in loads_object(text):
                if key.startswith('LOAN:') and key[5:].isdigit():
                    return int(key[5:])
        return None

    def state(self):
        return tuple(list(model.objects.order_by('pk').values()) for model in (
            Loan, BookCopy, Student, Operation, OperationResource, RequestReceipt, UndoRecord))

    def active_loans(self, student):
        return Loan.objects.filter(student=student, status='ACTIVE').count()

    # ---------------------------------------------------------------- commands
    def command(self, name, payload, versions, day, *, request_id=None,
                account=None, operator=DEFAULT_OPERATOR):
        context = OperatorContext(account or self.account,
                                  self.operator.pk if operator is DEFAULT_OPERATOR else operator,
                                  request_id or str(uuid4()), versions)
        with patch('library_core.commands.server_now', return_value=instant(day)):
            return execute(name, payload, context)

    def borrow_copy(self, copy, student, day=date(2026, 12, 1), **kwargs):
        result = self.command('BORROW', {'copy_id': copy.pk, 'student_id': student.pk},
                              self.versions(copy.pk, student.pk), day, **kwargs)
        return result['operation_id'], result['affected_ids']['loan_ids'][0]

    def renew_loan(self, loan_id, day=date(2026, 12, 5), **kwargs):
        loan = Loan.objects.get(pk=loan_id)
        return self.command('RENEW', {'loan_id': loan_id},
                            self.versions(loan.copy_id, loan.student_id, loan_id),
                            day, **kwargs)['operation_id']

    def return_loan(self, loan_id, day=date(2026, 12, 15), condition='GOOD', note='', **kwargs):
        loan = Loan.objects.get(pk=loan_id)
        payload = {'loan_id': loan_id, 'return_condition': condition, 'damage_note': note}
        return self.command('RETURN', payload,
                            self.versions(loan.copy_id, loan.student_id, loan_id),
                            day, **kwargs)['operation_id']

    def lose_loan(self, loan_id, day=date(2026, 12, 15), **kwargs):
        loan = Loan.objects.get(pk=loan_id)
        return self.command('MARK_LOST', {'loan_id': loan_id},
                            self.versions(loan.copy_id, loan.student_id, loan_id),
                            day, **kwargs)['operation_id']

    def repair_copy(self, copy_id, day=date(2026, 12, 15), **kwargs):
        return self.command('REPAIR', {'copy_id': copy_id}, self.versions(copy_id),
                            day, **kwargs)['operation_id']

    def undo_target(self, target_id, reason='录入错误', versions=None,
                    day=date(2026, 12, 16), **kwargs):
        if versions is None:
            versions = self.target_versions(target_id)
        return self.command('UNDO', {'target_operation_id': target_id, 'reason': reason},
                            versions, day, **kwargs)

    def reject(self, code, target_id, *, versions=None, reason='录入错误',
               day=date(2026, 12, 16), field=None, status=None):
        before = self.state()
        with self.assertRaises(DomainError) as caught:
            self.undo_target(target_id, reason=reason, versions=versions, day=day)
        self.assertEqual(caught.exception.code, code)
        if status is not None:
            self.assertEqual(caught.exception.status, status)
        if field is not None:
            self.assertIn(field, caught.exception.field_errors)
        self.assertEqual(self.state(), before)
        return caught.exception

    # ----------------------------------------------------------------- queries
    def preview(self, operation_id):
        return query('undo_preview', {'operation_id': operation_id}, self.account)

    def loans_listing(self, day, **filters):
        with patch('library_core.queries.server_now', return_value=instant(day)):
            return query('loans', filters, self.account)

    def history_listing(self, day, **filters):
        with patch('library_core.queries.server_now', return_value=instant(day)):
            return query('history', filters, self.account)

    @contextmanager
    def fault(self, point):
        """Inject a failure at a write point inside execute's transaction."""
        if point == 'undo_record':
            with patch.object(UndoRecord, 'save', side_effect=RuntimeError('fault')):
                yield
            return
        if point == 'receipt':
            original = RequestReceipt.save

            def fail_after_insert(receipt, *args, **kwargs):
                original(receipt, *args, **kwargs)
                raise RuntimeError('after receipt insert')

            with patch.object(RequestReceipt, 'save', side_effect=fail_after_insert):
                yield
            return
        raise AssertionError(point)


class UndoCommandTests(UndoFixture, TransactionTestCase):
    def test_ac331_payload_rules_and_identity_precede_any_write(self):
        copy, student = self.copy(), self.student()
        borrow, _ = self.borrow_copy(copy, student)
        versions = self.target_versions(borrow)
        cases = [
            ({'target_operation_id': borrow, 'reason': '   '}, 'reason'),
            ({'target_operation_id': borrow, 'reason': ' \u3000\n '}, 'reason'),
            ({'target_operation_id': borrow, 'reason': '损' * 1001}, 'reason'),
            ({'target_operation_id': borrow, 'reason': '损\x00失'}, 'reason'),
            ({'target_operation_id': borrow, 'reason': 7}, 'reason'),
            ({'target_operation_id': borrow, 'reason': None}, 'reason'),
            ({'target_operation_id': 0, 'reason': '录入错误'}, 'target_operation_id'),
            ({'target_operation_id': -1, 'reason': '录入错误'}, 'target_operation_id'),
            ({'target_operation_id': True, 'reason': '录入错误'}, 'target_operation_id'),
            ({'target_operation_id': str(borrow), 'reason': '录入错误'}, 'target_operation_id'),
            ({'target_operation_id': borrow}, None),
            ({'target_operation_id': borrow, 'reason': 'x', 'extra': 1}, None),
        ]
        for payload, field in cases:
            with self.subTest(payload=payload):
                before = self.state()
                with self.assertRaises(DomainError) as caught:
                    self.command('UNDO', payload, versions, date(2026, 12, 16))
                self.assertEqual((caught.exception.code, caught.exception.status),
                                 ('INVALID_INPUT', 400))
                if field:
                    self.assertIn(field, caught.exception.field_errors)
                self.assertEqual(self.state(), before)
        for account, operator, code, status in (
                (AnonymousUser(), self.operator.pk, 'AUTH_REQUIRED', 401),
                (self.account, None, 'OPERATOR_REQUIRED', 400)):
            with self.assertRaises(DomainError) as caught:
                self.command('UNDO', {'target_operation_id': borrow, 'reason': '录入错误'},
                             versions, date(2026, 12, 16), account=account, operator=operator)
            self.assertEqual((caught.exception.code, caught.exception.status), (code, status))
        self.assertFalse(UndoRecord.objects.exists())
        # The reason is trimmed for storage but kept as submitted for the digest.
        result = self.undo_target(borrow, reason='  ' + '损' * 1000 + '  ')
        self.assertEqual(UndoRecord.objects.get().reason, '损' * 1000)
        self.assertEqual(loads_object(Operation.objects.get(pk=result['operation_id']).input),
                         {'target_operation_id': borrow, 'reason': '  ' + '损' * 1000 + '  '})

    def test_ac332_undo_borrow_voids_the_loan_releases_the_slot_and_audits(self):
        copy, student = self.copy(), self.student()
        borrow, loan_id = self.borrow_copy(copy, student)
        self.assertEqual(self.active_loans(student), 1)
        result = self.undo_target(borrow, reason='  选错学生  ')

        loan = Loan.objects.get(pk=loan_id)
        self.assertEqual((loan.status, loan.ended_at), ('VOIDED', None))
        self.assertEqual((loan.return_condition, loan.damage_note), (None, None))
        self.assertEqual(self.active_loans(student), 0)
        self.assertEqual(result['affected_ids'], {'copy_ids': [copy.pk], 'student_ids': [student.pk],
                                                 'loan_ids': [loan_id]})
        self.assertEqual(result['versions'], {f'COPY:{copy.pk}': 3, f'STUDENT:{student.pk}': 3,
                                              f'LOAN:{loan_id}': 2})
        self.assertEqual(result['message'], f'已撤销操作 #{borrow}（借出）：选错学生')

        operation = Operation.objects.get(pk=result['operation_id'])
        self.assertEqual((operation.kind, operation.account_id, operation.operator_id,
                          operation.operator_name, operation.operator_student_no),
                         ('UNDO', self.account.pk, self.operator.pk, '撤销管理员', '009'))
        self.assertEqual(operation.occurred_at, instant(date(2026, 12, 16)))
        self.assertEqual(loads_object(operation.input),
                         {'target_operation_id': borrow, 'reason': '  选错学生  '})
        self.assertEqual(loads_object(operation.before_fields),
                         {f'LOAN:{loan_id}': {'status': 'ACTIVE'}})
        self.assertEqual(loads_object(operation.after_fields),
                         {f'LOAN:{loan_id}': {'status': 'VOIDED'}})
        self.assertEqual(set(operation.resources.values_list('resource_type', 'resource_id')),
                         {('COPY', copy.pk), ('STUDENT', student.pk)})

        record = UndoRecord.objects.get()
        self.assertEqual((record.target_operation_id, record.undo_operation_id, record.reason),
                         (borrow, operation.pk, '选错学生'))
        self.assertEqual((record.account_id, record.operator_id, record.operator_name,
                          record.operator_student_no, record.occurred_at),
                         (self.account.pk, self.operator.pk, '撤销管理员', '009',
                          instant(date(2026, 12, 16))))
        self.assertEqual(query('request_receipt', {'request_id': result['request_id']},
                               self.account)['result'], result)
        # The target operation and its snapshot are untouched.
        target = Operation.objects.get(pk=borrow)
        self.assertEqual((target.kind, loads_object(target.before_fields),
                          loads_object(target.after_fields)[f'LOAN:{loan_id}']['status']),
                         ('BORROW', {}, 'ACTIVE'))
        # The released slot is really available again on a later business day.
        self.borrow_copy(copy, student, day=date(2026, 12, 17))
        self.assertEqual(self.active_loans(student), 1)
        self.assertEqual(self.preview(borrow)['cannot_undo_code'], 'ALREADY_UNDONE')

    def test_ac333_undo_renew_restores_due_date_and_count_without_touching_slots(self):
        copy, student = self.copy(), self.student()
        _, loan_id = self.borrow_copy(copy, student, day=date(2026, 12, 1))
        renew = self.renew_loan(loan_id, day=date(2026, 12, 5))
        self.assertEqual((Loan.objects.get(pk=loan_id).due_on, Loan.objects.get(pk=loan_id).renew_count),
                         (date(2026, 12, 22), 1))
        result = self.undo_target(renew)
        loan = Loan.objects.get(pk=loan_id)
        self.assertEqual((loan.due_on, loan.renew_count, loan.status, loan.ended_at),
                         (date(2026, 12, 15), 0, 'ACTIVE', None))
        self.assertEqual(self.active_loans(student), 1)
        self.assertEqual(result['versions'],
                         {f'COPY:{copy.pk}': 4, f'STUDENT:{student.pk}': 4, f'LOAN:{loan_id}': 3})
        self.assertEqual(loads_object(Operation.objects.get(pk=result['operation_id']).after_fields),
                         {f'LOAN:{loan_id}': {'due_on': '2026-12-15', 'renew_count': 0}})
        # Renewal eligibility is judged again by the business date of the new attempt.
        self.renew_loan(loan_id, day=date(2026, 12, 13))
        loan.refresh_from_db()
        self.assertEqual((loan.due_on, loan.renew_count), (date(2026, 12, 22), 1))
        with self.assertRaises(DomainError) as caught:
            self.renew_loan(loan_id, day=date(2026, 12, 13))
        self.assertEqual(caught.exception.code, 'RENEW_NOT_ALLOWED')
        # The undo's own snapshot replays in 3.1 history: 12-22 back to 12-15.
        item = next(entry for entry in self.history_listing(
            date(2026, 12, 16), copy_code=copy.copy_code)['items']
            if entry['operation_id'] == result['operation_id'])
        self.assertEqual((item['kind'], item['before_due_on'], item['due_on']),
                         ('UNDO', '2026-12-22', '2026-12-15'))

    def test_ac334_undo_return_and_mark_lost_restore_an_overdue_active_loan(self):
        cases = [('GOOD', '', 'RETURNED'), ('DAMAGED', '  封面撕裂  ', 'RETURNED'),
                 (None, None, 'LOST')]
        for index, (condition, note, end_method) in enumerate(cases):
            with self.subTest(case=end_method, condition=condition):
                copy = self.copy(code=f'10{index}')
                student = self.student(no=f'10{index}')
                _, loan_id = self.borrow_copy(copy, student, day=date(2026, 12, 1))
                if condition is None:
                    target = self.lose_loan(loan_id, day=date(2026, 12, 15))
                else:
                    target = self.return_loan(loan_id, day=date(2026, 12, 15),
                                              condition=condition, note=note)
                self.undo_target(target, day=date(2026, 12, 16))

                loan = Loan.objects.get(pk=loan_id)
                self.assertEqual((loan.status, loan.ended_at, loan.return_condition,
                                  loan.damage_note), ('ACTIVE', None, None, None))
                self.assertEqual(loan.due_on, date(2026, 12, 15))
                self.assertEqual(BookCopy.objects.get(pk=copy.pk).condition, 'GOOD')
                self.assertEqual(self.active_loans(student), 1)

                item = next(entry for entry in self.loans_listing(
                    date(2026, 12, 16), status='ACTIVE')['items'] if entry['loan_id'] == loan_id)
                self.assertEqual((item['is_overdue'], item['overdue_days']), (True, 1))
                with self.assertRaises(DomainError) as blocked:
                    self.borrow_copy(self.copy(code=f'20{index}'), student,
                                     day=date(2026, 12, 16))
                self.assertEqual(blocked.exception.code, 'OVERDUE_BLOCKED')
                with self.assertRaises(DomainError) as blocked:
                    self.renew_loan(loan_id, day=date(2026, 12, 16))
                self.assertEqual(blocked.exception.code, 'OVERDUE_BLOCKED')

                # The original end facts survive in the immutable target snapshot.
                history = next(entry for entry in self.history_listing(
                    date(2026, 12, 16), copy_code=copy.copy_code)['items']
                    if entry['operation_id'] == target)
                self.assertEqual(history['end_method'], end_method)
                self.assertEqual(history['damage_note'],
                                 '封面撕裂' if condition == 'DAMAGED' else None)
                self.assertEqual(history['return_condition'], condition)

    def test_ac335_dependencies_block_and_unwind_one_operation_at_a_time(self):
        copy = self.copy()
        student = self.student()
        _, loan_id = self.borrow_copy(copy, student, day=date(2026, 12, 1))
        returned = self.return_loan(loan_id, day=date(2026, 12, 15),
                                    condition='DAMAGED', note='封面破损')
        repaired = self.repair_copy(copy.pk, day=date(2026, 12, 15))
        other = self.student(no='008', name='另一位')
        second_borrow, second_loan = self.borrow_copy(copy, other, day=date(2026, 12, 16))

        blocked = self.reject('DEPENDENCY_EXISTS', returned, status=409)
        self.assertEqual(blocked.blocking_operation_ids, [second_borrow, repaired])
        self.assertIn('先逐笔撤销', blocked.message)
        self.assertEqual([item['operation_id'] for item in
                          self.preview(returned)['blocking_operations']],
                         [second_borrow, repaired])

        self.undo_target(second_borrow, day=date(2026, 12, 17))
        self.assertEqual((Loan.objects.get(pk=second_loan).status,
                          BookCopy.objects.get(pk=copy.pk).condition), ('VOIDED', 'GOOD'))
        self.undo_target(repaired, day=date(2026, 12, 17))
        self.assertEqual(BookCopy.objects.get(pk=copy.pk).condition, 'DAMAGED')
        self.undo_target(returned, day=date(2026, 12, 17))
        loan = Loan.objects.get(pk=loan_id)
        self.assertEqual((loan.status, loan.return_condition, loan.damage_note,
                          BookCopy.objects.get(pk=copy.pk).condition),
                         ('ACTIVE', None, None, 'GOOD'))
        # Three single undos, no cascade, and the borrow is still effective history.
        self.assertEqual(UndoRecord.objects.count(), 3)
        self.assertFalse(UndoRecord.objects.filter(target_operation_id=second_loan).exists())

    def test_ac336_a_preview_never_authorises_a_stale_or_infeasible_write(self):
        copy, student = self.copy(), self.student()
        _, loan_id = self.borrow_copy(copy, student, day=date(2026, 12, 1))
        returned = self.return_loan(loan_id, day=date(2026, 12, 15))
        preview = self.preview(returned)
        self.assertTrue(preview['can_undo'])
        for code in ('008', '009'):
            self.borrow_copy(self.copy(code=code), student, day=date(2026, 12, 15))
        self.reject('STALE_VERSION', returned, versions=preview['versions'], status=409)
        self.assertEqual(Loan.objects.get(pk=loan_id).status, 'RETURNED')
        # A new request id with fresh versions hits the new dependencies instead.
        self.reject('DEPENDENCY_EXISTS', returned, status=409)

        # Trial-only refusals: current rows changed with no operation behind them.
        limit_copy, limit_student = self.copy(code='011'), self.student(no='011')
        _, limit_loan = self.borrow_copy(limit_copy, limit_student, day=date(2026, 12, 1))
        limit_target = self.return_loan(limit_loan, day=date(2026, 12, 15))
        for code in ('012', '013'):
            Loan.objects.create(copy=self.copy(code=code), student=limit_student,
                                borrowed_on=date(2026, 12, 16), due_on=date(2026, 12, 30))
        self.assertEqual(self.reject('LIMIT_REACHED', limit_target, status=409).code,
                         'LIMIT_REACHED')

        duplicate_copy, duplicate_student = self.copy(code='014'), self.student(no='014')
        _, duplicate_loan = self.borrow_copy(duplicate_copy, duplicate_student,
                                             day=date(2026, 12, 1))
        duplicate_target = self.return_loan(duplicate_loan, day=date(2026, 12, 15))
        Loan.objects.create(copy=duplicate_copy, student=self.student(no='015', name='同册'),
                            borrowed_on=date(2026, 12, 16), due_on=date(2026, 12, 30))
        self.reject('COPY_UNAVAILABLE', duplicate_target, status=409)

        for deactivate, label in (
                (lambda row: BookCopy.objects.filter(pk=row.pk).update(is_effective=False),
                 '实体册'),
                (lambda row: Student.objects.filter(pk=row.pk).update(is_effective=False),
                 '学生资料')):
            index = len(label)
            copy_row, student_row = self.copy(code=f'4{index}0'), self.student(no=f'4{index}0')
            _, chain_loan = self.borrow_copy(copy_row, student_row, day=date(2026, 12, 1))
            chain_target = self.return_loan(chain_loan, day=date(2026, 12, 15))
            deactivate(copy_row if label == '实体册' else student_row)
            error = self.reject('NOT_FOUND', chain_target, status=404)
            self.assertIn(label, error.message)

        copy_row, student_row = self.copy(code='450'), self.student(no='450')
        _, chain_loan = self.borrow_copy(copy_row, student_row, day=date(2026, 12, 1))
        chain_target = self.return_loan(chain_loan, day=date(2026, 12, 15))
        versions = self.target_versions(chain_target)
        Loan.objects.filter(pk=chain_loan).delete()
        self.reject('NOT_FOUND', chain_target, versions=versions, status=404)
        self.assertEqual(UndoRecord.objects.count(), 0)

    def test_expected_versions_must_cover_exactly_the_target_resources(self):
        copy, student = self.copy(code='060'), self.student(no='060')
        borrow, _ = self.borrow_copy(copy, student, day=date(2026, 12, 1))
        full = self.target_versions(borrow)
        partial = {key: value for key, value in full.items() if not key.startswith('LOAN:')}
        error = self.reject('INVALID_INPUT', borrow, versions=partial,
                            field='expected_versions', status=400)
        self.assertIn('缺少', error.field_errors['expected_versions'][0])
        surplus = dict(full, **{'COPY:999999': 1})
        error = self.reject('INVALID_INPUT', borrow, versions=surplus,
                            field='expected_versions', status=400)
        self.assertIn('多余', error.field_errors['expected_versions'][0])
        self.assertEqual(UndoRecord.objects.count(), 0)

    def test_ac337_replay_conflict_already_undone_and_undo_of_undo(self):
        copy, student = self.copy(), self.student()
        borrow, _ = self.borrow_copy(copy, student)
        request_id, versions = str(uuid4()), self.target_versions(borrow)
        first = self.undo_target(borrow, reason='录错', versions=versions, request_id=request_id)
        after_first = self.state()
        self.assertEqual(self.command('UNDO', {'target_operation_id': borrow, 'reason': '录错'},
                                      versions, date(2026, 12, 16), request_id=request_id), first)
        self.assertEqual(self.state(), after_first)
        with self.assertRaises(DomainError) as conflict:
            self.command('UNDO', {'target_operation_id': borrow, 'reason': '录错  '},
                         versions, date(2026, 12, 16), request_id=request_id)
        self.assertEqual((conflict.exception.code, conflict.exception.status),
                         ('IDEMPOTENCY_CONFLICT', 409))
        self.assertEqual(self.state(), after_first)
        # A new request id is refused by the undo relation, not by the versions.
        self.reject('ALREADY_UNDONE', borrow, versions=versions, status=409)
        # UNDO is itself not reversible.
        error = self.reject('INVALID_INPUT', first['operation_id'], status=400)
        self.assertIn('撤销操作本身不可撤销', error.message)
        self.assertEqual(UndoRecord.objects.count(), 1)

    def test_unknown_schema_and_non_restorable_kinds_never_write(self):
        targets = self._five_kinds()
        for kind, target in targets.items():
            with self.subTest(kind=kind):
                original = Operation.objects.get(pk=target)
                legacy = Operation.objects.create(
                    kind=kind, account=self.account, operator=self.operator,
                    operator_name='撤销管理员', operator_student_no='009',
                    occurred_at=original.occurred_at, input=dumps({'note': 'legacy'}),
                    before_fields=original.before_fields, after_fields=original.after_fields,
                    schema_version=2)
                for relation in original.resources.all():
                    OperationResource.objects.create(operation=legacy, resource_type=relation.resource_type,
                                                     resource_id=relation.resource_id)
                error = self.reject('INVALID_INPUT', legacy.pk, status=400)
                self.assertIn('无法识别的快照版本', error.message)
        # REGISTER_COPY is undoable since 3.4; a row without its COPY relation is
        # still an unrecoverable snapshot shape, exactly like a bare BORROW.
        register = Operation.objects.create(
            kind='REGISTER_COPY', account=self.account, operator=self.operator,
            operator_name='撤销管理员', operator_student_no='009',
            occurred_at=instant(date(2026, 12, 1)), input='{}', before_fields='{}',
            after_fields='{}', schema_version=1)
        error = self.reject('INVALID_INPUT', register.pk, versions={}, status=400)
        self.assertIn('快照缺少', error.message)
        bare = Operation.objects.create(
            kind='BORROW', account=self.account, operator=self.operator,
            operator_name='撤销管理员', operator_student_no='009',
            occurred_at=instant(date(2026, 12, 1)), input='{}', before_fields='{}',
            after_fields='{}', schema_version=1)
        error = self.reject('INVALID_INPUT', bare.pk, versions={}, status=400)
        self.assertIn('快照缺少', error.message)

    def _five_kinds(self):
        """One independent, currently undoable target per undoable kind."""
        targets = {}
        for index, kind in enumerate(('BORROW', 'RENEW', 'RETURN', 'MARK_LOST', 'REPAIR')):
            copy = self.copy(code=f'30{index}')
            student = self.student(no=f'30{index}')
            borrow, loan_id = self.borrow_copy(copy, student, day=date(2026, 12, 1))
            if kind == 'BORROW':
                targets[kind] = borrow
            elif kind == 'RENEW':
                targets[kind] = self.renew_loan(loan_id, day=date(2026, 12, 5))
            elif kind == 'RETURN':
                targets[kind] = self.return_loan(loan_id, day=date(2026, 12, 15),
                                                 condition='DAMAGED', note='封面破损')
            elif kind == 'MARK_LOST':
                targets[kind] = self.lose_loan(loan_id, day=date(2026, 12, 15))
            else:
                self.return_loan(loan_id, day=date(2026, 12, 15),
                                 condition='DAMAGED', note='封面破损')
                targets[kind] = self.repair_copy(copy.pk, day=date(2026, 12, 15))
        return targets

    def test_ac339_injected_write_faults_roll_back_and_the_same_request_can_retry(self):
        targets = self._five_kinds()
        # The independent undo below consumes the BORROW target, so the five-kind
        # loop needs its own borrow to keep BORROW covered like the other kinds.
        spare_borrow, _ = self.borrow_copy(self.copy(code='390'), self.student(no='390'),
                                           day=date(2026, 12, 1))
        independent = self.undo_target(targets['BORROW'], reason='先撤销一笔')
        loop_targets = dict(targets, BORROW=spare_borrow)
        baseline = self.state()
        for kind, target in loop_targets.items():
            for point in ('undo_record', 'receipt'):
                with self.subTest(kind=kind, point=point):
                    versions = self.target_versions(target)
                    with self.fault(point), self.assertLogs('library_core.commands', 'ERROR'):
                        with self.assertRaises(DomainError) as caught:
                            self.command('UNDO', {'target_operation_id': target, 'reason': '录错'},
                                         versions, date(2026, 12, 16))
                    self.assertEqual((caught.exception.code, caught.exception.status),
                                     ('INTERNAL_ERROR', 500))
                    self.assertEqual(self.state(), baseline)
        self.assertEqual(UndoRecord.objects.count(), 1)
        self.assertEqual(UndoRecord.objects.get().undo_operation_id, independent['operation_id'])
        # After a fault the same request id retries cleanly.
        for kind in ('BORROW', 'RENEW', 'RETURN', 'MARK_LOST', 'REPAIR'):
            target = loop_targets[kind]
            versions = self.target_versions(target)
            request_id = str(uuid4())
            with self.fault('receipt'), self.assertLogs('library_core.commands', 'ERROR'):
                with self.assertRaises(DomainError):
                    self.command('UNDO', {'target_operation_id': target, 'reason': '录错'},
                                 versions, date(2026, 12, 16), request_id=request_id)
            result = self.command('UNDO', {'target_operation_id': target, 'reason': '录错'},
                                  versions, date(2026, 12, 16), request_id=request_id)
            self.assertEqual(UndoRecord.objects.filter(
                target_operation_id=target).get().undo_operation_id, result['operation_id'])

    def test_ac338_two_connections_undo_the_same_renewal_exactly_once(self):
        self.assertTrue(Path(connections['default'].settings_dict['NAME']).is_file())
        copy, student = self.copy(), self.student()
        _, loan_id = self.borrow_copy(copy, student, day=date(2026, 12, 1))
        renew = self.renew_loan(loan_id, day=date(2026, 12, 5))
        versions = self.target_versions(renew)
        barrier = Barrier(2, timeout=5)

        def submit(request_id):
            connection = connections['default']
            connection.ensure_connection()
            identifier = id(connection.connection)
            context = OperatorContext(self.account, self.operator.pk, request_id, versions)
            try:
                barrier.wait()
                return identifier, execute('UNDO', {'target_operation_id': renew,
                                                    'reason': '录错'}, context)
            except DomainError as error:
                return identifier, error.code
            finally:
                connections.close_all()

        with patch('library_core.commands.server_now',
                   return_value=instant(date(2026, 12, 16))), \
                ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = [future.result(timeout=15) for future in
                        [pool.submit(submit, str(uuid4())) for _ in range(2)]]
        self.assertEqual(len({identifier for identifier, _ in outcomes}), 2)
        self.assertEqual(sum(isinstance(value, dict) for _, value in outcomes), 1)
        self.assertIn([value for _, value in outcomes if isinstance(value, str)][0],
                      {'STALE_VERSION', 'ALREADY_UNDONE', 'BUSY'})
        loan = Loan.objects.get(pk=loan_id)
        self.assertEqual((loan.due_on, loan.renew_count, loan.status),
                         (date(2026, 12, 15), 0, 'ACTIVE'))
        self.assertEqual(self.target_versions(renew)[f'LOAN:{loan_id}'], 3)
        self.assertEqual(UndoRecord.objects.count(), 1)
        self.assertEqual(RequestReceipt.objects.filter(operation__kind='UNDO').count(), 1)

    def test_restart_then_replay_reads_back_the_persisted_undo(self):
        copy, student = self.copy(), self.student()
        borrow, loan_id = self.borrow_copy(copy, student)
        request_id, versions = str(uuid4()), self.target_versions(borrow)
        result = self.undo_target(borrow, reason='重启前撤销', versions=versions,
                                  request_id=request_id)
        connections.close_all()  # every pooled connection dropped: next read is a fresh open
        self.assertEqual(Loan.objects.get(pk=loan_id).status, 'VOIDED')
        record = UndoRecord.objects.get()
        self.assertEqual((record.target_operation_id, record.undo_operation_id, record.reason),
                         (borrow, result['operation_id'], '重启前撤销'))
        self.assertEqual(self.preview(result['operation_id'])['cannot_undo_code'],
                         'UNDO_NOT_REVERSIBLE')
        self.assertEqual(self.preview(borrow)['undo_record']['reason'], '重启前撤销')
        self.assertEqual(query('request_receipt', {'request_id': request_id},
                               self.account)['result'], result)
        self.assertEqual(self.undo_target(borrow, reason='重启前撤销', versions=versions,
                                          request_id=request_id), result)
        self.assertEqual((Operation.objects.count(), UndoRecord.objects.count()), (2, 1))


class UndoHttpTests(UndoFixture, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.client = Client(enforce_csrf_checks=True)
        self.copy_row = self.copy()
        self.student_row = self.student()
        self.borrow, self.loan_pk = self.borrow_copy(self.copy_row, self.student_row,
                                                     day=date(2026, 12, 1))
        self.url = f'/operations/{self.borrow}/undo'

    def token(self):
        self.client.get('/login')
        return self.client.cookies['csrftoken'].value

    @staticmethod
    def hidden_fields(response):
        parser = FormParser()
        parser.feed(response.content.decode())
        return parser.forms[0]['hidden']

    def test_anonymous_and_logged_out_submissions_redirect_to_login(self):
        page = self.client.get(self.url)
        self.assertEqual(page.status_code, 302)
        self.assertIn('/login', page['Location'])
        self.assertEqual(self.client.post(self.url, {'csrfmiddlewaretoken': self.token()}
                                          ).status_code, 302)
        self.client.force_login(self.account)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        logged_out = self.client.post(self.url, {'csrfmiddlewaretoken': self.token()})
        self.assertEqual(logged_out.status_code, 302)
        self.assertIn('/login', logged_out['Location'])
        self.client.force_login(self.account)
        Session.objects.update(expire_date=django_timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.assertEqual(self.client.post(self.url, {'csrfmiddlewaretoken': self.token()}
                                          ).status_code, 302)
        self.assertFalse(UndoRecord.objects.exists())

    def test_missing_or_foreign_csrf_is_rejected(self):
        self.client.force_login(self.account)
        self.assertEqual(self.client.post(self.url, {'reason': '录错'}).status_code, 403)
        fields = self.hidden_fields(self.client.get(self.url))
        foreign = Client(enforce_csrf_checks=True)
        foreign.force_login(self.account)
        stolen = self.token()
        self.assertEqual(foreign.post(self.url, dict(fields, reason='录错',
                                                     csrfmiddlewaretoken=stolen)).status_code, 403)
        self.assertFalse(UndoRecord.objects.exists())

    def test_confirmation_page_renders_the_previewed_identity(self):
        self.client.force_login(self.account)
        page = self.client.get(self.url)
        self.assertEqual(page.status_code, 200)
        content = page.content.decode()
        self.assertIn('确认撤销', content)
        self.assertIn('实体册 007 模拟图书（完好）', content)
        self.assertIn('学生 一班 007 模拟学生', content)
        self.assertIn('可以撤销', content)
        self.assertIn('释放一个在借名额', content)
        self.assertIn('<textarea', content)
        self.assertIn('operator_id', content)
        fields = self.hidden_fields(page)
        self.assertEqual(fields['target_operation_id'], str(self.borrow))
        self.assertEqual(loads_object(fields['expected_versions']),
                         {f'COPY:{self.copy_row.pk}': 2, f'STUDENT:{self.student_row.pk}': 2,
                          f'LOAN:{self.loan_pk}': 1})
        self.assertEqual(self.client.get(self.url + '?x=1').status_code, 400)
        self.assertEqual(self.client.post(self.url, {'reason': '录错'}).status_code, 403)

    def test_non_undoable_targets_render_without_a_form(self):
        self.client.force_login(self.account)
        self.undo_target(self.borrow)
        page = self.client.get(self.url)
        content = page.content.decode()
        self.assertEqual(page.status_code, 200)
        self.assertIn('ALREADY_UNDONE', content)
        self.assertNotIn('<form', content)
        undo_operation = Operation.objects.get(kind='UNDO')
        page = self.client.get(f'/operations/{undo_operation.pk}/undo')
        self.assertEqual(page.status_code, 200)
        self.assertNotIn('<form', page.content.decode())

    def test_post_rejects_unknown_duplicate_and_mismatched_fields_without_writes(self):
        self.client.force_login(self.account)
        fields = self.hidden_fields(self.client.get(self.url))
        before = self.state()
        response = self.client.post(self.url, dict(fields, reason='录错', unknown='1'))
        self.assertEqual(response.status_code, 400)
        duplicated = urlencode([
            ('csrfmiddlewaretoken', fields['csrfmiddlewaretoken']),
            ('target_operation_id', fields['target_operation_id']),
            ('target_operation_id', fields['target_operation_id']),
            ('reason', '录错'), ('request_id', fields['request_id']),
            ('expected_versions', fields['expected_versions']),
            ('operator_id', str(self.operator.pk))])
        response = self.client.post(self.url, duplicated,
                                    content_type='application/x-www-form-urlencoded')
        self.assertEqual(response.status_code, 400)
        response = self.client.post(self.url, dict(fields, reason='录错',
                                                   target_operation_id=str(self.borrow + 1),
                                                   operator_id=str(self.operator.pk)))
        self.assertEqual(response.status_code, 400)
        self.assertIn('目标操作编号与地址不一致', response.content.decode())
        self.assertEqual(self.state(), before)

    def test_post_without_operator_keeps_the_request_id_and_writes_nothing(self):
        self.client.force_login(self.account)
        fields = self.hidden_fields(self.client.get(self.url))
        before = self.state()
        response = self.client.post(self.url, dict(fields, reason='录错'))
        self.assertContains(response, 'OPERATOR_REQUIRED', status_code=400)
        retry = self.hidden_fields(response)
        self.assertEqual(retry['request_id'], fields['request_id'])
        self.assertEqual(retry['reason'], '录错')
        self.assertEqual(self.state(), before)

    def test_post_with_a_blank_reason_corrects_the_same_request(self):
        self.client.force_login(self.account)
        fields = self.hidden_fields(self.client.get(self.url))
        fields['operator_id'] = str(self.operator.pk)
        before = self.state()
        blank = self.client.post(self.url, dict(fields, reason='   '))
        self.assertContains(blank, '请填写撤销原因', status_code=400)
        self.assertContains(blank, '<textarea', status_code=400)
        corrected = self.hidden_fields(blank)
        self.assertEqual(corrected['request_id'], fields['request_id'])
        self.assertNotIn('reason', corrected)
        self.assertEqual(self.state(), before)
        too_long = self.client.post(self.url, dict(fields, reason='损' * 1001))
        self.assertContains(too_long, '最多1000字符', status_code=400)
        self.assertEqual(self.state(), before)
        success = self.client.post(self.url, dict(corrected, reason='选错册'))
        self.assertEqual(success.status_code, 303)
        self.assertEqual(success['Location'],
                         f'/requests/{fields["request_id"]}')
        self.assertEqual(loads_object(UndoRecord.objects.get().undo_operation.input),
                         {'target_operation_id': self.borrow, 'reason': '选错册'})

    def test_post_success_redirects_to_the_receipt_and_replays_idempotently(self):
        self.client.force_login(self.account)
        fields = self.hidden_fields(self.client.get(self.url))
        fields['operator_id'] = str(self.operator.pk)
        with patch('library_core.commands.server_now',
                   return_value=instant(date(2026, 12, 12))):
            response = self.client.post(self.url, dict(fields, reason='录错借出'))
        self.assertEqual(response.status_code, 303)
        location = response['Location']
        self.assertEqual(location, f'/requests/{fields["request_id"]}')
        receipt = self.client.get(location)
        self.assertContains(receipt, f'已撤销操作 #{self.borrow}（借出）：录错借出')
        self.assertContains(receipt, str(self.loan_pk))
        self.assertEqual(Loan.objects.get(pk=self.loan_pk).status, 'VOIDED')
        record = UndoRecord.objects.get()
        self.assertEqual((record.operator_name, record.operator_student_no, record.reason),
                         ('撤销管理员', '009', '录错借出'))
        self.assertEqual(record.occurred_at, instant(date(2026, 12, 12)))
        # The response may be lost: the same request returns the original receipt.
        self.assertEqual(self.client.post(self.url, dict(fields, reason='录错借出'))['Location'],
                         location)
        self.assertEqual((Operation.objects.filter(kind='UNDO').count(),
                          UndoRecord.objects.count()), (1, 1))
        after = self.client.get(self.url)
        self.assertContains(after, 'ALREADY_UNDONE')
        self.assertNotContains(after, '<form')
        self.assertEqual(self.client.post(self.url, dict(fields, reason='录错借出  ')).status_code,
                         409)
        history = self.client.get('/history')
        self.assertContains(history, f'#{record.undo_operation_id} 撤销')
        self.assertContains(history, '（已撤销）')
        self.assertContains(history, '录错借出')

    def test_post_dependency_conflict_keeps_the_request_and_input(self):
        self.client.force_login(self.account)
        fields = self.hidden_fields(self.client.get(self.url))
        fields['operator_id'] = str(self.operator.pk)
        # A later borrow for the same student appears after the page was rendered.
        second, _ = self.borrow_copy(self.copy(code='099'), self.student_row,
                                     day=date(2026, 12, 5))
        # Fresh versions but a live dependency: the dependency is what refuses.
        fields['expected_versions'] = dumps(self.target_versions(self.borrow))
        before = self.state()
        response = self.client.post(self.url, dict(fields, reason='录错'))
        self.assertContains(response, 'DEPENDENCY_EXISTS', status_code=409)
        self.assertContains(response, '先逐笔撤销', status_code=409)
        retry = self.hidden_fields(response)
        self.assertEqual(retry['request_id'], fields['request_id'])
        self.assertEqual(retry['reason'], '录错')
        self.assertEqual(self.state(), before)
        # Undoing the later borrow releases the chain for the same request id.
        self.undo_target(second)
        retry['expected_versions'] = dumps(self.target_versions(self.borrow))
        self.assertEqual(self.client.post(self.url, dict(retry))['Location'],
                         f'/requests/{fields["request_id"]}')

    def test_post_with_stale_versions_is_refused(self):
        copy, student = self.copy(code='050'), self.student(no='050')
        _, loan_id = self.borrow_copy(copy, student, day=date(2026, 12, 1))
        returned = self.return_loan(loan_id, day=date(2026, 12, 15))
        self.client.force_login(self.account)
        url = f'/operations/{returned}/undo'
        fields = self.hidden_fields(self.client.get(url))
        fields['operator_id'] = str(self.operator.pk)
        self.borrow_copy(self.copy(code='051'), student, day=date(2026, 12, 15))
        before = self.state()
        response = self.client.post(url, dict(fields, reason='录错'))
        self.assertContains(response, 'STALE_VERSION', status_code=409)
        self.assertContains(response, '撤销未完成', status_code=409)
        self.assertContains(response, '重新预览并刷新版本', status_code=409)
        self.assertNotContains(response, '独立的新借出', status_code=409)
        self.assertEqual(self.state(), before)
        self.assertEqual(Loan.objects.get(pk=loan_id).status, 'RETURNED')

    def test_post_reports_a_busy_write_as_retryable(self):
        self.client.force_login(self.account)
        fields = self.hidden_fields(self.client.get(self.url))
        fields['operator_id'] = str(self.operator.pk)
        before = self.state()
        busy = DomainError('BUSY', '数据库忙，请沿用原请求号重试。', status=503, retryable=True)
        with patch('history.views.execute', side_effect=busy):
            response = self.client.post(self.url, dict(fields, reason='录错'))
        self.assertContains(response, 'BUSY', status_code=503)
        self.assertContains(response, '撤销未完成', status_code=503)
        self.assertIn(fields['request_id'], response.content.decode())
        self.assertEqual(self.state(), before)

    def test_get_failure_renders_the_preview_page_instead_of_a_retry_loop(self):
        self.client.force_login(self.account)
        missing = self.client.get('/operations/999999/undo')
        self.assertEqual(missing.status_code, 404)
        self.assertNotContains(missing, '重试本次查询', status_code=404)
        self.assertNotContains(missing, '<form', status_code=404)
        rejected = self.client.get(f'/operations/{self.borrow}/undo?x=1')
        self.assertEqual(rejected.status_code, 400)
        self.assertNotContains(rejected, '重试本次查询', status_code=400)

    def test_post_reselects_a_deactivated_operator_with_the_original_request(self):
        second_operator = Operator.objects.create(name='另一位管理员', student_no='010')
        self.client.force_login(self.account)
        fields = self.hidden_fields(self.client.get(self.url))
        fields['operator_id'] = str(self.operator.pk)
        before = self.state()

        def deactivate(*args, **kwargs):
            from accounts.operator_context import build_operator_context
            context = build_operator_context(*args, **kwargs)
            Operator.objects.filter(pk=self.operator.pk).update(active=False)
            return context

        with patch('history.views.build_operator_context', side_effect=deactivate):
            rejected = self.client.post(self.url, dict(fields, reason='录错'))
        self.assertContains(rejected, 'OPERATOR_REQUIRED', status_code=400)
        retry = self.hidden_fields(rejected)
        self.assertNotIn('operator_id', retry)
        self.assertEqual(retry['request_id'], fields['request_id'])
        self.assertEqual(self.state(), before)
        Operator.objects.filter(pk=self.operator.pk).update(active=True)
        done = self.client.post(self.url, dict(retry, operator_id=str(second_operator.pk),
                                               reason='录错'))
        self.assertEqual(done.status_code, 303)
        self.assertEqual(UndoRecord.objects.get().operator_id, second_operator.pk)

    def test_preview_links_to_the_confirmation_page(self):
        self.client.force_login(self.account)
        preview = self.client.get(f'/history/{self.borrow}/undo-preview')
        self.assertContains(preview, self.url)
        self.assertContains(preview, '填写原因并撤销')
        self.assertNotContains(preview, '<form')
        self.assertNotContains(preview, '<button')
