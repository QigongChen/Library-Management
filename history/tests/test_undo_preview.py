"""Isolated operation/undo fixtures for the read-only undo preview (story 3.2).

The story deliberately does not depend on the 2.4-2.5 write commands, so these
tests create immutable Operation/OperationResource/UndoRecord rows and the Loan
rows that describe the state the preview must judge.
"""
from datetime import datetime, timedelta, timezone

from django.contrib.sessions.models import Session
from django.test import TransactionTestCase
from django.utils import timezone as django_timezone

from catalog.models import BookCopy
from loans.models import Loan
from students.models import Student
from library_core.errors import DomainError
from library_core.models import Operation, UndoRecord
from library_core.queries import query
from library_core.serialization import dumps
from .test_queries import HistoryFixture

UTC = timezone.utc


class UndoFixture(HistoryFixture):
    databases = {'default', 'read'}
    occurred = datetime(2026, 12, 1, tzinfo=UTC)

    def loan(self, pk, *, copy=None, student=None, status='ACTIVE'):
        values = dict(pk=pk, copy=copy or self.copy, student=student or self.student,
                      borrowed_on='2026-12-01', due_on='2026-12-15', status=status)
        if status in ('RETURNED', 'LOST'):
            values.update(ended_at=datetime(2026, 12, 10, tzinfo=UTC),
                          return_condition='GOOD' if status == 'RETURNED' else None)
        return Loan.objects.create(**values)

    def borrow_fields(self, loan_id, *, copy=None, student=None):
        copy, student = copy or self.copy, student or self.student
        return {f'LOAN:{loan_id}': {'copy_id': copy.pk, 'student_id': student.pk,
            'borrowed_on': '2026-12-01', 'due_on': '2026-12-15', 'renew_count': 0,
            'status': 'ACTIVE', 'ended_at': None, 'return_condition': None, 'damage_note': None}}

    def return_fields(self, loan_id, condition='GOOD'):
        return {f'LOAN:{loan_id}': {'due_on': '2026-12-15', 'status': 'RETURNED',
            'ended_at': '2026-12-10T04:00:00+00:00', 'return_condition': condition,
            'damage_note': None if condition == 'GOOD' else '封面破损'}}

    def copy_fields(self, condition):
        return {f'COPY:{self.copy.pk}': {'copy_code': self.copy.copy_code,
                                         'title': self.copy.title, 'condition': condition}}


class UndoPreviewQueryTests(UndoFixture, TransactionTestCase):
    def preview(self, operation_id):
        return query('undo_preview', {'operation_id': operation_id}, self.account)

    def test_ac321_valid_borrow_preview_is_read_only(self):
        borrow = self.operation('BORROW', after=self.borrow_fields(1))
        self.loan(1)
        result = self.preview(borrow.pk)
        self.assertTrue(result['can_undo'])
        self.assertIsNone(result['cannot_undo_code'])
        self.assertEqual(result['blocking_operations'], [])
        self.assertEqual(result['violations'], [])
        self.assertEqual(result['versions'], {f'COPY:{self.copy.pk}': 1,
                                              f'STUDENT:{self.student.pk}': 1, 'LOAN:1': 1})
        self.assertTrue(result['as_of'].endswith('+00:00'))
        self.assertEqual((result['operation_id'], result['kind'], result['loan_id']), (borrow.pk, 'BORROW', 1))
        self.assertEqual(Loan.objects.get(pk=1).status, 'ACTIVE')

    def test_ac322_later_student_dependencies_block_in_descending_order(self):
        returned = self.operation('RETURN', before={'LOAN:7': {'due_on': '2026-12-15'}},
                                  after=self.return_fields(7))
        self.loan(7, status='RETURNED')
        borrow_115 = self.operation('BORROW', after=self.borrow_fields(8))
        borrow_120 = self.operation('BORROW', after=self.borrow_fields(9))
        other_student = Student.objects.create(class_name='二班', student_no='008', name='周')
        other_copy = BookCopy.objects.create(copy_code='099', title='其他', author='作者')
        borrow_121 = self.operation('BORROW', after=self.borrow_fields(10, copy=other_copy, student=other_student),
                                    copy=other_copy, student=other_student)
        result = self.preview(returned.pk)
        self.assertFalse(result['can_undo'])
        self.assertEqual(result['cannot_undo_code'], 'BLOCKED')
        self.assertEqual([item['operation_id'] for item in result['blocking_operations']],
                         [borrow_120.pk, borrow_115.pk])
        self.assertNotIn(borrow_121.pk, [item['operation_id'] for item in result['blocking_operations']])
        for item in result['blocking_operations']:
            self.assertEqual(item['kind'], 'BORROW')
            self.assertIn(f'STUDENT:{self.student.pk}', item['shared_resources'])

    def test_ac323_same_copy_dependencies_follow_operation_ids(self):
        returned = self.operation('RETURN', before={'LOAN:3': {'due_on': '2026-12-15'}},
                                  after=self.return_fields(3, 'DAMAGED'))
        repaired = self.operation('REPAIR', before=self.copy_fields('DAMAGED'),
                                  after=self.copy_fields('GOOD'))
        borrowed = self.operation('BORROW', after=self.borrow_fields(4))
        first = self.preview(returned.pk)
        self.assertEqual([item['operation_id'] for item in first['blocking_operations']], [borrowed.pk, repaired.pk])
        for item in first['blocking_operations']:
            self.assertIn(f'COPY:{self.copy.pk}', item['shared_resources'])
        second = self.preview(repaired.pk)
        self.assertEqual([item['operation_id'] for item in second['blocking_operations']], [borrowed.pk])

    def test_ac324_undone_dependency_leaves_no_blocker(self):
        returned = self.operation('RETURN', before={'LOAN:3': {'due_on': '2026-12-15'}},
                                  after=self.return_fields(3, 'DAMAGED'))
        repaired = self.operation('REPAIR', before=self.copy_fields('DAMAGED'),
                                  after=self.copy_fields('GOOD'))
        borrowed = self.operation('BORROW', after=self.borrow_fields(4))
        undo = self.operation('UNDO')
        UndoRecord.objects.create(target_operation=borrowed, undo_operation=undo, reason='录错',
            account=self.account, operator=self.operator, operator_name='管理员',
            operator_student_no='009', occurred_at=self.occurred)
        self.loan(4, status='VOIDED')
        repaired_preview = self.preview(repaired.pk)
        self.assertTrue(repaired_preview['can_undo'])
        self.assertNotIn(borrowed.pk, [item['operation_id'] for item in repaired_preview['blocking_operations']])
        self.assertNotIn(undo.pk, [item['operation_id'] for item in repaired_preview['blocking_operations']])
        already = self.preview(borrowed.pk)
        self.assertEqual((already['can_undo'], already['cannot_undo_code']), (False, 'ALREADY_UNDONE'))
        self.assertEqual(already['undo_record'], dict(undo_operation_id=undo.pk, reason='录错',
            occurred_at='2026-12-01T08:00:00+08:00', operator_name='管理员', operator_student_no='009'))
        undo_preview = self.preview(undo.pk)
        self.assertEqual((undo_preview['can_undo'], undo_preview['cannot_undo_code']),
                         (False, 'UNDO_NOT_REVERSIBLE'))
        self.assertEqual(self.preview(returned.pk)['cannot_undo_code'], 'BLOCKED')

    def test_ac325_trial_violations_without_blockers(self):
        returned = self.operation('RETURN', before={'LOAN:5': {'due_on': '2026-12-15'}},
                                  after=self.return_fields(5))
        self.loan(5, status='RETURNED')
        other_student = Student.objects.create(class_name='二班', student_no='008', name='周')
        before_versions = {f'COPY:{self.copy.pk}': self.copy.version,
                           f'STUDENT:{self.student.pk}': self.student.version, 'LOAN:5': 1}

        def assert_violation(code):
            result = self.preview(returned.pk)
            self.assertEqual(result['blocking_operations'], [])
            self.assertFalse(result['can_undo'])
            self.assertEqual(result['cannot_undo_code'], 'VIOLATES_RULES')
            self.assertIn(code, [item['code'] for item in result['violations']])
            self.assertEqual(result['versions'], before_versions)

        # Another ACTIVE loan on the same copy makes the restored loan duplicate it.
        duplicate = self.loan(6, student=other_student)
        assert_violation('COPY_ALREADY_ON_LOAN')
        duplicate.status = 'RETURNED'
        duplicate.ended_at = datetime(2026, 12, 11, tzinfo=UTC)
        duplicate.return_condition = 'GOOD'
        duplicate.save()

        # A third ACTIVE loan for the same student breaks the two-copy limit.
        extra_copies = [BookCopy.objects.create(copy_code=code, title='册', author='作者')
                        for code in ('098', '097')]
        extras = [self.loan(pk, copy=copy) for pk, copy in zip((7, 8), extra_copies)]
        assert_violation('STUDENT_LIMIT_REACHED')
        for extra in extras:
            extra.delete()

        # A damaged copy cannot be restored to ACTIVE.
        self.copy.condition = 'DAMAGED'
        self.copy.save()
        assert_violation('COPY_UNAVAILABLE')

    def test_repair_restoration_requires_copy_to_be_free(self):
        repaired = self.operation('REPAIR', before=self.copy_fields('DAMAGED'),
                                  after=self.copy_fields('GOOD'))
        other_student = Student.objects.create(class_name='二班', student_no='008', name='周')
        self.loan(6, student=other_student)
        result = self.preview(repaired.pk)
        self.assertEqual(result['cannot_undo_code'], 'VIOLATES_RULES')
        self.assertEqual([item['code'] for item in result['violations']], ['COPY_ON_LOAN'])

    def test_blocked_takes_precedence_over_trial_violations(self):
        returned = self.operation('RETURN', before={'LOAN:7': {'due_on': '2026-12-15'}},
                                  after=self.return_fields(7))
        self.loan(7, status='RETURNED')
        blocker = self.operation('BORROW', after=self.borrow_fields(8))
        self.loan(8)
        result = self.preview(returned.pk)
        self.assertEqual(result['cannot_undo_code'], 'BLOCKED')
        self.assertEqual([item['operation_id'] for item in result['blocking_operations']], [blocker.pk])
        self.assertEqual(result['violations'], [])

    def test_inactive_resources_and_missing_loan_are_not_restorable(self):
        returned = self.operation('RETURN', before={'LOAN:9': {'due_on': '2026-12-15'}},
                                  after=self.return_fields(9))
        self.loan(9, status='RETURNED')
        self.copy.is_effective = False
        self.copy.save()
        self.student.is_effective = False
        self.student.save()
        result = self.preview(returned.pk)
        self.assertEqual(result['cannot_undo_code'], 'VIOLATES_RULES')
        self.assertEqual([item['code'] for item in result['violations']],
                         ['COPY_INACTIVE', 'STUDENT_INACTIVE'])
        missing = self.operation('RETURN', before={'LOAN:10': {'due_on': '2026-12-15'}},
                                 after=self.return_fields(10))
        self.assertEqual([item['code'] for item in self.preview(missing.pk)['violations']],
                         ['LOAN_MISSING'])

    def test_resources_and_shared_keys_follow_the_team_contract(self):
        borrow = self.operation('BORROW', after=self.borrow_fields(1))
        self.loan(1)
        later = self.operation('RENEW', before={'LOAN:1': {'due_on': '2026-12-15'}},
                               after={'LOAN:1': {'due_on': '2026-12-22', 'renew_count': 1}})
        result = self.preview(borrow.pk)
        self.assertEqual(result['resources'][f'COPY:{self.copy.pk}'],
                         dict(copy_code='001', title='星空', condition='GOOD', is_effective=True))
        self.assertEqual(result['resources'][f'STUDENT:{self.student.pk}'],
                         dict(class_name='一班', student_no='007', name='林', is_effective=True))
        self.assertEqual(result['blocking_operations'][0]['shared_resources'],
                         [f'COPY:{self.copy.pk}', f'STUDENT:{self.student.pk}'])
        self.assertEqual(result['blocking_operations'][0]['operation_id'], later.pk)

    def test_non_undoable_targets_explain_themselves(self):
        register = self.operation('REGISTER_COPY', after=self.copy_fields('GOOD'))
        borrow = self.operation('BORROW', after=self.borrow_fields(1))
        future = self.operation('BORROW', after=self.borrow_fields(2))
        # 3.4 puts registrations inside the per-operation undo scope; this one is
        # only blocked by the two later borrows sharing its copy and student.
        blocked_registration = self.preview(register.pk)
        self.assertEqual(blocked_registration['cannot_undo_code'], 'BLOCKED')
        self.assertEqual([item['operation_id'] for item in blocked_registration['blocking_operations']],
                         [future.pk, borrow.pk])
        blocked = self.preview(borrow.pk)
        self.assertEqual(blocked['cannot_undo_code'], 'BLOCKED')
        self.assertEqual([item['operation_id'] for item in blocked['blocking_operations']], [future.pk])
        legacy = Operation.objects.using('default').create(
            kind='BORROW', account=self.account, operator=self.operator,
            operator_name='管理员', operator_student_no='009', occurred_at=self.occurred,
            input=dumps({}), before_fields=dumps({}), after_fields=dumps(self.borrow_fields(3)),
            schema_version=2)
        result = self.preview(legacy.pk)
        self.assertEqual((result['can_undo'], result['cannot_undo_code']), (False, 'UNSUPPORTED_SCHEMA'))

    def test_missing_snapshot_is_not_recoverable(self):
        bare = self.operation('BORROW')
        result = self.preview(bare.pk)
        self.assertEqual((result['can_undo'], result['cannot_undo_code']), (False, 'UNSUPPORTED_SNAPSHOT'))

    def test_parameter_validation_and_leaks(self):
        with self.assertRaises(DomainError) as caught:
            query('undo_preview', {}, self.account)
        self.assertEqual((caught.exception.code, caught.exception.status), ('INVALID_INPUT', 400))
        for filters in ({'operation_id': 0}, {'operation_id': -1}, {'operation_id': True},
                        {'operation_id': '1'}, {'operation_id': 1, 'extra': 2}):
            with self.assertRaises(DomainError) as caught:
                query('undo_preview', filters, self.account)
            self.assertEqual(caught.exception.code, 'INVALID_INPUT')
        self.operation('BORROW', after=self.borrow_fields(1))
        with self.assertRaises(DomainError) as caught:
            query('undo_preview', {'operation_id': 999999}, self.account)
        self.assertEqual((caught.exception.code, caught.exception.status), ('NOT_FOUND', 404))
        self.assertNotIn(self.copy.copy_code, caught.exception.message)

    def test_preview_never_writes(self):
        from django.db import connections
        from library_core.models import RequestReceipt
        borrow = self.operation('BORROW', after=self.borrow_fields(1))
        self.loan(1)
        before = dict(operations=Operation.objects.using('default').count(),
                      undo_records=UndoRecord.objects.using('default').count(),
                      receipts=RequestReceipt.objects.using('default').count())

        def reject_write(execute, sql, params, many, context):
            if sql.lstrip().split()[0].upper() in {'INSERT', 'UPDATE', 'DELETE', 'REPLACE'}:
                raise AssertionError(sql)
            return execute(sql, params, many, context)

        with connections['default'].execute_wrapper(reject_write), connections['read'].execute_wrapper(reject_write):
            self.preview(borrow.pk)
        self.assertEqual(Loan.objects.get(pk=1).status, 'ACTIVE')
        self.assertEqual(Operation.objects.using('default').count(), before['operations'])
        self.assertEqual(UndoRecord.objects.using('default').count(), before['undo_records'])
        self.assertEqual(RequestReceipt.objects.using('default').count(), before['receipts'])
        self.assertEqual((BookCopy.objects.get(pk=self.copy.pk).version,
                          Student.objects.get(pk=self.student.pk).version), (1, 1))


class UndoPreviewViewTests(UndoFixture, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.borrow = self.operation('BORROW', after=self.borrow_fields(1))
        self.loan(1)

    def test_authentication_required_for_page_and_api(self):
        page = self.client.get(f'/history/{self.borrow.pk}/undo-preview')
        self.assertEqual(page.status_code, 302)
        self.assertIn('/login', page['Location'])
        response = self.client.get(f'/history/{self.borrow.pk}/undo-preview/query')
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()['code'], 'AUTH_REQUIRED')
        self.assertNotIn('COPY:', response.content.decode())

    def test_logged_out_and_expired_session_do_not_leak(self):
        self.client.force_login(self.account)
        self.client.logout()
        self.assertEqual(self.client.get(f'/history/{self.borrow.pk}/undo-preview').status_code, 302)
        self.assertEqual(self.client.get(f'/history/{self.borrow.pk}/undo-preview/query').status_code, 401)
        self.client.force_login(self.account)
        Session.objects.update(expire_date=django_timezone.now() - timedelta(seconds=1))
        page = self.client.get(f'/history/{self.borrow.pk}/undo-preview')
        self.assertEqual(page.status_code, 302)
        api = self.client.get(f'/history/{self.borrow.pk}/undo-preview/query')
        self.assertEqual(api.status_code, 401)
        self.assertNotIn(self.copy.copy_code, api.content.decode())

    def test_page_and_api_render_without_submit_form(self):
        self.client.force_login(self.account)
        page = self.client.get(f'/history/{self.borrow.pk}/undo-preview')
        self.assertEqual(page.status_code, 200)
        content = page.content.decode()
        self.assertIn('可以撤销', content)
        self.assertIn(f'COPY:{self.copy.pk}', content)
        self.assertIn('实体册 001 星空（完好）', content)
        self.assertIn('学生 一班 007 林', content)
        self.assertIn('借阅 #1', content)
        self.assertNotIn('<form', content)
        self.assertNotIn('<button', content)
        self.assertNotIn('csrfmiddlewaretoken', content)
        api = self.client.get(f'/history/{self.borrow.pk}/undo-preview/query')
        self.assertEqual(api.status_code, 200)
        self.assertEqual(api.json()['can_undo'], True)
        self.assertEqual(api.json()['versions'], {f'COPY:{self.copy.pk}': 1,
                                                  f'STUDENT:{self.student.pk}': 1, 'LOAN:1': 1})
        self.assertEqual(api.json()['resources'][f'COPY:{self.copy.pk}'],
                         dict(copy_code='001', title='星空', condition='GOOD', is_effective=True))

    def test_already_undone_page_shows_undo_record(self):
        undo = self.operation('UNDO')
        UndoRecord.objects.create(target_operation=self.borrow, undo_operation=undo, reason='录错',
            account=self.account, operator=self.operator, operator_name='管理员',
            operator_student_no='009', occurred_at=self.occurred)
        self.client.force_login(self.account)
        page = self.client.get(f'/history/{self.borrow.pk}/undo-preview')
        content = page.content.decode()
        self.assertEqual(page.status_code, 200)
        self.assertIn('ALREADY_UNDONE', content)
        self.assertIn(f'被 #{undo.pk} 撤销', content)
        self.assertIn('录错', content)
        self.assertIn('未执行恢复试算', content)
        self.assertNotIn('恢复后仍满足', content)

    def test_blocked_page_lists_descending_dependencies(self):
        self.operation('RENEW', before={'LOAN:1': {'due_on': '2026-12-15'}},
                       after={'LOAN:1': {'due_on': '2026-12-22', 'renew_count': 1}})
        second = self.operation('RETURN', before={'LOAN:1': {'due_on': '2026-12-22'}},
                                after=self.return_fields(1))
        self.client.force_login(self.account)
        page = self.client.get(f'/history/{self.borrow.pk}/undo-preview')
        content = page.content.decode()
        self.assertEqual(page.status_code, 200)
        self.assertIn('BLOCKED', content)
        self.assertLess(content.index(f'#{second.pk}'), content.index(f'#{(second.pk - 1)}'))
        self.assertIn('共享资源', content)
        self.assertIn(f'/history/{second.pk}/undo-preview', content)
        self.assertNotIn('恢复后仍满足', content)
        self.assertNotIn('<form', content)

    def test_unknown_and_invalid_operation_ids(self):
        self.client.force_login(self.account)
        for url in ('/history/999999/undo-preview', '/history/999999/undo-preview/query'):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 404)
            self.assertNotIn(self.copy.copy_code, response.content.decode())
            self.assertNotIn('COPY:', response.content.decode())
        for url in ('/history/0/undo-preview', '/history/0/undo-preview/query'):
            self.assertEqual(self.client.get(url).status_code, 400)

    def test_extra_or_duplicate_parameters_rejected(self):
        self.client.force_login(self.account)
        for url in (f'/history/{self.borrow.pk}/undo-preview?x=1',
                    f'/history/{self.borrow.pk}/undo-preview?x=1&x=2',
                    f'/history/{self.borrow.pk}/undo-preview/query?x=1',
                    f'/history/{self.borrow.pk}/undo-preview/query?x=1&x=2'):
            self.assertEqual(self.client.get(url).status_code, 400)

    def test_non_get_methods_rejected(self):
        self.client.force_login(self.account)
        self.assertEqual(self.client.post(f'/history/{self.borrow.pk}/undo-preview').status_code, 405)
        self.assertEqual(self.client.post(f'/history/{self.borrow.pk}/undo-preview/query').status_code, 405)

    def test_violation_page_explains_rules_without_submit_controls(self):
        current = Loan.objects.get(pk=1)
        current.status, current.ended_at, current.return_condition = 'RETURNED', datetime(2026, 12, 11, tzinfo=UTC), 'GOOD'
        current.save()
        returned = self.operation('RETURN', before={'LOAN:5': {'due_on': '2026-12-15'}},
                                  after=self.return_fields(5))
        self.loan(5, status='RETURNED')
        other_student = Student.objects.create(class_name='二班', student_no='008', name='周')
        self.loan(6, student=other_student)
        self.client.force_login(self.account)
        page = self.client.get(f'/history/{returned.pk}/undo-preview')
        content = page.content.decode()
        self.assertEqual(page.status_code, 200)
        self.assertIn('VIOLATES_RULES', content)
        self.assertIn('COPY_ALREADY_ON_LOAN', content)
        self.assertIn('无共享同一资源且未被撤销的后续操作', content)
        self.assertNotIn('<form', content)
        self.assertNotIn('<button', content)

    def test_history_entries_link_to_preview(self):
        self.client.force_login(self.account)
        page = self.client.get('/history')
        self.assertContains(page, f'/history/{self.borrow.pk}/undo-preview')
