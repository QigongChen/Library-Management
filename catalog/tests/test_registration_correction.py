"""Story 3.4: preview of an archived registration, and re-registering that entity.

State is built with the real REGISTER_*/UNDO commands. Only "a live loan with no
operation behind it" is created directly, because no command can produce it.
"""
from datetime import date, datetime, time, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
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
from library_core.serialization import loads_object
from loans.models import Loan
from students.models import Student


def instant(day):
    """The UTC instant whose Beijing business date is ``day``."""
    return datetime.combine(day, time(3), tzinfo=timezone.utc)


class CorrectionFixture:
    databases = {'default', 'read'}

    def setUp(self):
        self.account = get_user_model().objects.create_user('correction-shared')
        self.operator = Operator.objects.create(name='纠错管理员', student_no='009')
        self.second_operator = Operator.objects.create(name='另一位管理员', student_no='010')

    # ---------------------------------------------------------------- commands
    def command(self, name, payload, versions=None, day=date(2026, 12, 1), request_id=None):
        context = OperatorContext(self.account, self.operator.pk, request_id or str(uuid4()),
                                  versions or {})
        with patch('library_core.commands.server_now', return_value=instant(day)):
            return execute(name, payload, context)

    def copy_versions(self, copy_id):
        return {f'COPY:{copy_id}': BookCopy.objects.get(pk=copy_id).version}

    def student_versions(self, student_id):
        return {f'STUDENT:{student_id}': Student.objects.get(pk=student_id).version}

    def register_copy(self, code='007', title='旧书名', author='旧作者', day=date(2026, 12, 1)):
        return self.command('REGISTER_COPY',
                            {'copy_code': code, 'title': title, 'author': author}, {}, day)

    def register_student(self, no='007', name='旧姓名', class_name='一班', day=date(2026, 12, 1)):
        return self.command('REGISTER_STUDENT',
                            {'class_name': class_name, 'student_no': no, 'name': name}, {}, day)

    def undo(self, target_id, versions, day=date(2026, 12, 3)):
        return self.command('UNDO', {'target_operation_id': target_id, 'reason': '录错'},
                            versions, day)

    def archived_copy(self, code='007'):
        """A registered copy whose registration has been undone (archive state)."""
        operation = self.register_copy(code=code)['operation_id']
        copy = BookCopy.objects.get(copy_code=code)
        self.undo(operation, self.copy_versions(copy.pk))
        copy.refresh_from_db()
        return copy

    def archived_student(self, no='007', class_name='一班'):
        operation = self.register_student(no=no, class_name=class_name)['operation_id']
        student = Student.objects.get(class_name=class_name, student_no=no)
        self.undo(operation, self.student_versions(student.pk))
        student.refresh_from_db()
        return student

    def reregister_copy(self, copy, **changes):
        payload = {'copy_code': copy.copy_code, 'title': '新书名', 'author': '新作者',
                   'same_entity_ack': True, **changes}
        return self.command('REGISTER_COPY', payload, self.copy_versions(copy.pk))

    def reregister_student(self, student, **changes):
        payload = {'class_name': student.class_name, 'student_no': student.student_no,
                   'name': '新姓名', 'same_entity_ack': True, **changes}
        return self.command('REGISTER_STUDENT', payload, self.student_versions(student.pk))

    # ----------------------------------------------------------------- queries
    def preview(self, **filters):
        return query('registration_preview', filters, self.account)

    def state(self):
        return tuple(list(model.objects.order_by('pk').values()) for model in (
            BookCopy, Student, Loan, Operation, OperationResource, RequestReceipt, UndoRecord))


class RegistrationPreviewTests(CorrectionFixture, TransactionTestCase):
    def test_copy_preview_reports_new_live_archived_and_referenced(self):
        new = self.preview(resource_type='COPY', copy_code='999')
        self.assertEqual(set(new), {'as_of', 'resource_type', 'existing_id', 'existing_record',
                                    'is_effective', 'versions', 'can_reregister'})
        self.assertEqual((new['existing_id'], new['existing_record'], new['is_effective'],
                          new['versions'], new['can_reregister']),
                         (None, None, None, {}, False))
        self.assertTrue(new['as_of'].endswith('+00:00'))

        operation = self.register_copy()['operation_id']
        copy = BookCopy.objects.get()
        live = self.preview(resource_type='COPY', copy_code=' 007 ')
        self.assertEqual((live['existing_id'], live['is_effective'], live['can_reregister']),
                         (copy.pk, True, False))
        self.assertEqual(live['existing_record'],
                         dict(copy_id=copy.pk, copy_code='007', title='旧书名', author='旧作者'))
        self.assertEqual(live['versions'], {f'COPY:{copy.pk}': 1})

        self.undo(operation, self.copy_versions(copy.pk))
        archived = self.preview(resource_type='COPY', copy_code='007')
        self.assertEqual((archived['existing_id'], archived['is_effective'],
                          archived['can_reregister']), (copy.pk, False, True))
        self.assertEqual(archived['versions'], {f'COPY:{copy.pk}': 2})
        self.assertEqual(archived['existing_record']['author'], '旧作者')

        student = Student.objects.create(class_name='一班', student_no='008', name='林')
        loan = Loan.objects.create(copy=copy, student=student, borrowed_on=date(2026, 12, 1),
                                   due_on=date(2026, 12, 15), status='RETURNED',
                                   ended_at=instant(date(2026, 12, 3)), return_condition='GOOD')
        referenced = self.preview(resource_type='COPY', copy_code='007')
        self.assertEqual((referenced['existing_id'], referenced['is_effective'],
                          referenced['can_reregister']), (copy.pk, False, False))
        loan.status, loan.ended_at, loan.return_condition = 'VOIDED', None, None
        loan.save()
        self.assertTrue(self.preview(resource_type='COPY', copy_code='007')['can_reregister'])

    def test_student_preview_reports_new_live_archived_and_referenced(self):
        new = self.preview(resource_type='STUDENT', class_name='一班', student_no='007')
        self.assertEqual((new['existing_id'], new['existing_record'], new['is_effective'],
                          new['versions'], new['can_reregister']), (None, None, None, {}, False))

        operation = self.register_student()['operation_id']
        student = Student.objects.get()
        live = self.preview(resource_type='STUDENT', class_name='一班', student_no='007')
        self.assertEqual((live['existing_id'], live['is_effective'], live['can_reregister']),
                         (student.pk, True, False))
        self.assertEqual(live['existing_record'],
                         dict(student_id=student.pk, class_name='一班', student_no='007',
                              name='旧姓名'))
        self.assertEqual(live['versions'], {f'STUDENT:{student.pk}': 1})

        self.undo(operation, self.student_versions(student.pk))
        archived = self.preview(resource_type='STUDENT', class_name='一班', student_no='007')
        self.assertEqual((archived['existing_id'], archived['is_effective'],
                          archived['can_reregister']), (student.pk, False, True))

        Loan.objects.create(copy=BookCopy.objects.create(copy_code='700', title='书', author='人'),
                            student=student, borrowed_on=date(2026, 12, 1),
                            due_on=date(2026, 12, 15))
        self.assertFalse(self.preview(resource_type='STUDENT', class_name='一班',
                                      student_no='007')['can_reregister'])

    def test_preview_validates_every_filter_shape_without_writing(self):
        before = self.state()
        for filters in ({}, {'resource_type': 'COPY'}, {'copy_code': '007'},
                        {'resource_type': 'COPY', 'copy_code': ''},
                        {'resource_type': 'COPY', 'copy_code': ' '},
                        {'resource_type': 'COPY', 'copy_code': '007', 'class_name': '一班'},
                        {'resource_type': 'COPY', 'copy_code': 7},
                        {'resource_type': 'COPY', 'copy_code': 'x' * 65},
                        {'resource_type': 'STUDENT', 'class_name': '一班'},
                        {'resource_type': 'STUDENT', 'class_name': '', 'student_no': '007'},
                        {'resource_type': 'STUDENT', 'class_name': '一班', 'student_no': ''},
                        {'resource_type': 'STUDENT', 'class_name': '一班', 'student_no': '007',
                         'name': '林'},
                        {'resource_type': 'STUDENT', 'class_name': '一班', 'student_no': 7},
                        {'resource_type': 'LOAN', 'copy_code': '007'}):
            with self.subTest(filters=filters), self.assertRaises(DomainError) as caught:
                self.preview(**filters)
            self.assertEqual((caught.exception.code, caught.exception.status),
                             ('INVALID_INPUT', 400))
        self.assertEqual(self.state(), before)


class CopyReregistrationTests(CorrectionFixture, TransactionTestCase):
    def test_reregistration_reactivates_the_original_row_and_audits_the_change(self):
        copy = self.archived_copy()
        original_id = copy.pk
        result = self.reregister_copy(copy)
        self.assertEqual(result['message'], '实体册重新登记成功。')
        self.assertEqual(result['affected_ids'],
                         {'copy_ids': [original_id], 'student_ids': [], 'loan_ids': []})
        self.assertEqual(result['versions'], {f'COPY:{original_id}': 3})
        copy.refresh_from_db()
        self.assertEqual((copy.pk, copy.is_effective, copy.version, copy.condition,
                          copy.copy_code, copy.title, copy.author),
                         (original_id, True, 3, 'GOOD', '007', '新书名', '新作者'))
        self.assertEqual(BookCopy.objects.count(), 1)

        operation = Operation.objects.get(pk=result['operation_id'])
        self.assertEqual(operation.kind, 'REGISTER_COPY')
        self.assertEqual(loads_object(operation.input),
                         {'copy_code': '007', 'title': '新书名', 'author': '新作者',
                          'same_entity_ack': True})
        self.assertEqual(loads_object(operation.before_fields),
                         {f'COPY:{original_id}': {'title': '旧书名', 'author': '旧作者',
                                                  'is_effective': False}})
        self.assertEqual(loads_object(operation.after_fields),
                         {f'COPY:{original_id}': {'title': '新书名', 'author': '新作者',
                                                  'is_effective': True}})
        self.assertEqual(list(OperationResource.objects.filter(operation=operation)
                              .values_list('resource_type', 'resource_id')),
                         [('COPY', original_id)])
        self.assertEqual(query('copies', {}, self.account)['items'][0]['copy_id'], original_id)

    def test_only_the_changed_fields_enter_the_snapshots(self):
        copy = self.archived_copy()
        result = self.reregister_copy(copy, title='旧书名', author='新作者')
        operation = Operation.objects.get(pk=result['operation_id'])
        self.assertEqual(loads_object(operation.before_fields),
                         {f'COPY:{copy.pk}': {'author': '旧作者', 'is_effective': False}})
        self.assertEqual(loads_object(operation.after_fields),
                         {f'COPY:{copy.pk}': {'author': '新作者', 'is_effective': True}})
        copy.refresh_from_db()
        self.assertEqual((copy.title, copy.author), ('旧书名', '新作者'))

    def test_rejections_never_write_and_never_reuse_the_id_for_another_key(self):
        copy = self.archived_copy()
        versions = self.copy_versions(copy.pk)
        base = {'copy_code': '007', 'title': '新书名', 'author': '新作者'}
        before = self.state()
        for payload, expected_versions, code, status, field in [
                (dict(base), versions, 'INVALID_INPUT', 400, 'same_entity_ack'),
                (dict(base, same_entity_ack=False), versions, 'INVALID_INPUT', 400, 'same_entity_ack'),
                (dict(base, same_entity_ack='true'), versions, 'INVALID_INPUT', 400, 'same_entity_ack'),
                (dict(base, same_entity_ack=1), versions, 'INVALID_INPUT', 400, 'same_entity_ack'),
                (dict(base, same_entity_ack=True), {f'COPY:{copy.pk}': 1}, 'STALE_VERSION', 409, None),
                (dict(base, same_entity_ack=True), {'COPY:999999': 1}, 'NOT_FOUND', 404, None),
                (dict(base, same_entity_ack=True), {'COPY:1': 1, 'STUDENT:1': 1},
                 'INVALID_INPUT', 400, 'expected_versions'),
                (dict(base, same_entity_ack=True), {'LOAN:1': 1}, 'INVALID_INPUT', 400,
                 'expected_versions'),
                (dict(base, copy_code='008', same_entity_ack=True), versions, 'INVALID_INPUT', 400,
                 'copy_code')]:
            with self.subTest(payload=payload, versions=expected_versions):
                with self.assertRaises(DomainError) as caught:
                    self.command('REGISTER_COPY', payload, expected_versions)
                self.assertEqual((caught.exception.code, caught.exception.status), (code, status))
                if field:
                    self.assertIn(field, caught.exception.field_errors)
                self.assertEqual(self.state(), before)
        self.assertEqual(BookCopy.objects.count(), 1)
        self.assertFalse(BookCopy.objects.get().is_effective)

    def test_a_still_effective_row_and_a_live_reference_are_both_refused(self):
        self.register_copy()
        effective = BookCopy.objects.get()
        with self.assertRaises(DomainError) as caught:
            self.reregister_copy(effective)
        self.assertEqual((caught.exception.code, caught.exception.status), ('INVALID_INPUT', 409))
        self.assertIn('仍然有效', caught.exception.message)

        archived = self.archived_copy(code='008')
        student = Student.objects.create(class_name='一班', student_no='008', name='林')
        Loan.objects.create(copy=archived, student=student, borrowed_on=date(2026, 12, 1),
                            due_on=date(2026, 12, 15), status='RETURNED',
                            ended_at=instant(date(2026, 12, 3)), return_condition='GOOD')
        before = self.state()
        with self.assertRaises(DomainError) as caught:
            self.reregister_copy(archived)
        self.assertEqual((caught.exception.code, caught.exception.status),
                         ('DEPENDENCY_EXISTS', 409))
        self.assertIn('未撤销的借阅', caught.exception.message)
        self.assertEqual(self.state(), before)
        archived.refresh_from_db()
        self.assertEqual((archived.is_effective, archived.title, archived.author),
                         (False, '旧书名', '旧作者'))

    def test_first_registration_accepts_absence_and_rejects_the_declaration(self):
        with self.assertRaises(DomainError) as caught:
            self.command('REGISTER_COPY',
                         {'copy_code': '007', 'title': '书', 'author': '人',
                          'same_entity_ack': True}, {})
        self.assertEqual((caught.exception.code, caught.exception.status), ('INVALID_INPUT', 400))
        self.assertIn('same_entity_ack', caught.exception.field_errors)
        self.assertIn('首次登记不接受同一对象声明', caught.exception.field_errors['same_entity_ack'][0])
        self.assertFalse(BookCopy.objects.exists())
        for payload in ({'copy_code': '007', 'title': '书', 'author': '人'},
                        {'copy_code': '007', 'title': '书', 'author': '人', 'same_entity_ack': False}):
            with self.subTest(payload=payload):
                BookCopy.objects.all().delete()
                result = self.command('REGISTER_COPY', payload, {}, request_id=str(uuid4()))
                self.assertEqual(result['message'], '实体册登记成功。')
                self.assertEqual(BookCopy.objects.get().copy_code, '007')

    def test_write_point_faults_roll_the_reregistration_back(self):
        copy = self.archived_copy()
        versions = self.copy_versions(copy.pk)
        payload = {'copy_code': '007', 'title': '新书名', 'author': '新作者',
                   'same_entity_ack': True}
        before = self.state()
        for target in ['library_core.commands.Operation.objects',
                       'library_core.commands.OperationResource.objects',
                       'library_core.commands.RequestReceipt.objects']:
            with self.subTest(target=target), patch(target) as manager:
                if target.endswith('RequestReceipt.objects'):
                    manager.using.return_value.filter.return_value.first.return_value = None
                manager.using.return_value.create.side_effect = RuntimeError('injected')
                manager.using.return_value.bulk_create.side_effect = RuntimeError('injected')
                with self.assertLogs('library_core.commands', level='ERROR'):
                    with self.assertRaises(DomainError) as caught:
                        self.command('REGISTER_COPY', payload, versions)
                self.assertEqual(caught.exception.code, 'INTERNAL_ERROR')
            self.assertEqual(self.state(), before)
        copy.refresh_from_db()
        self.assertEqual((copy.is_effective, copy.version, copy.title, copy.author),
                         (False, 2, '旧书名', '旧作者'))
        # The same archived version still works once the fault is gone.
        self.assertEqual(self.reregister_copy(copy)['versions'], {f'COPY:{copy.pk}': 3})


class StudentReregistrationTests(CorrectionFixture, TransactionTestCase):
    def test_reregistration_keeps_class_and_number_and_leaves_the_other_class_alone(self):
        other = Student.objects.create(class_name='二班', student_no='007', name='二班同学')
        student = self.archived_student()
        original_id = student.pk
        result = self.reregister_student(student, name='新姓名')
        self.assertEqual(result['message'], '学生重新登记成功。')
        self.assertEqual(result['versions'], {f'STUDENT:{original_id}': 3})
        student.refresh_from_db()
        self.assertEqual((student.pk, student.class_name, student.student_no, student.name,
                          student.is_effective, student.version),
                         (original_id, '一班', '007', '新姓名', True, 3))
        other.refresh_from_db()
        self.assertEqual((other.name, other.is_effective, other.version), ('二班同学', True, 1))
        self.assertEqual(Student.objects.count(), 2)
        operation = Operation.objects.get(pk=result['operation_id'])
        self.assertEqual(loads_object(operation.before_fields),
                         {f'STUDENT:{original_id}': {'name': '旧姓名', 'is_effective': False}})
        self.assertEqual(loads_object(operation.after_fields),
                         {f'STUDENT:{original_id}': {'name': '新姓名', 'is_effective': True}})
        # The old name survives in the immutable registration history.
        history = query('history', {'class_name': '一班', 'student_no': '007'}, self.account)
        names = [item['after_fields'].get(f'STUDENT:{original_id}', {}).get('name')
                 for item in history['items']]
        self.assertIn('旧姓名', names)
        self.assertIn('新姓名', names)

    def test_student_rejections_and_first_registration_rules(self):
        student = self.archived_student()
        versions = self.student_versions(student.pk)
        base = {'class_name': '一班', 'student_no': '007', 'name': '新姓名'}
        before = self.state()
        for payload, expected_versions, code, status, field in [
                (dict(base), versions, 'INVALID_INPUT', 400, 'same_entity_ack'),
                (dict(base, same_entity_ack=False), versions, 'INVALID_INPUT', 400,
                 'same_entity_ack'),
                (dict(base, same_entity_ack=True), {f'STUDENT:{student.pk}': 1},
                 'STALE_VERSION', 409, None),
                (dict(base, student_no='008', same_entity_ack=True), versions, 'INVALID_INPUT',
                 400, 'student_no'),
                (dict(base, class_name='二班', same_entity_ack=True), versions, 'INVALID_INPUT',
                 400, 'student_no')]:
            with self.subTest(payload=payload):
                with self.assertRaises(DomainError) as caught:
                    self.command('REGISTER_STUDENT', payload, expected_versions)
                self.assertEqual((caught.exception.code, caught.exception.status), (code, status))
                if field:
                    self.assertIn(field, caught.exception.field_errors)
                self.assertEqual(self.state(), before)
        with self.assertRaises(DomainError) as caught:
            self.command('REGISTER_STUDENT',
                         {'class_name': '二班', 'student_no': '008', 'name': '新',
                          'same_entity_ack': True}, {})
        self.assertIn('same_entity_ack', caught.exception.field_errors)


class RegistrationHttpTests(CorrectionFixture, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.account)

    def reregistration_form(self, path):
        page = self.client.get(path)
        self.assertEqual(page.status_code, 200)
        parser = FormParser()
        parser.feed(page.content.decode())
        return next(form for form in parser.forms if form['attrs'].get('method') == 'post'), page

    def copy_path(self, code='007'):
        return '/registrations?resource_type=COPY&copy_code=' + code

    def student_path(self, no='007', class_name='一班'):
        return f'/registrations?resource_type=STUDENT&class_name={class_name}&student_no={no}'

    def test_page_renders_the_lookup_forms_and_is_linked_from_the_navigation(self):
        page = self.client.get('/registrations')
        self.assertEqual(page.status_code, 200)
        content = page.content.decode()
        self.assertIn('按业务键取回原资料', content)
        self.assertIn('name="resource_type" value="COPY"', content)
        self.assertIn('name="resource_type" value="STUDENT"', content)
        self.assertNotIn('<form method="post"', content)
        self.assertIn('/registrations', self.links(self.client.get('/')))

    @staticmethod
    def links(response):
        from html.parser import HTMLParser

        class Links(HTMLParser):
            def __init__(parser):
                super().__init__()
                parser.links = []

            def handle_starttag(parser, tag, attrs):
                if tag == 'a':
                    parser.links.append(dict(attrs).get('href'))

        parser = Links()
        parser.feed(response.content.decode())
        return parser.links

    def test_page_renders_the_four_outcomes(self):
        fresh = self.client.get(self.copy_path('999'))
        self.assertEqual(fresh.status_code, 200)
        self.assertIn('这是一次首次登记', fresh.content.decode())
        self.assertIn('/copies', fresh.content.decode())

        operation = self.register_copy()['operation_id']
        live = self.client.get(self.copy_path())
        self.assertIn('仍然有效，不能重登', live.content.decode())
        self.assertNotIn('name="same_entity_ack"', live.content.decode())

        copy = BookCopy.objects.get()
        self.undo(operation, self.copy_versions(copy.pk))
        archived = self.client.get(self.copy_path())
        content = archived.content.decode()
        self.assertIn('可以登记为同一对象', content)
        self.assertIn('name="same_entity_ack" value="true"', content)
        self.assertIn('action="/copies"', content)
        self.assertIn('旧作者', content)

        Loan.objects.create(copy=copy, student=Student.objects.create(
            class_name='一班', student_no='008', name='林'), borrowed_on=date(2026, 12, 1),
            due_on=date(2026, 12, 15))
        referenced = self.client.get(self.copy_path())
        self.assertIn('仍有未撤销的借阅引用', referenced.content.decode())
        self.assertNotIn('name="same_entity_ack"', referenced.content.decode())

        student = Student.objects.create(class_name='一班', student_no='009', name='黄')
        Student.objects.filter(pk=student.pk).update(is_effective=False)
        form, page = self.reregistration_form(self.student_path('009'))
        self.assertEqual(form['attrs']['action'], '/students')
        self.assertIn('name="same_entity_ack" value="true"', page.content.decode())

    def test_missing_or_duplicate_filters_are_rejected(self):
        for path in ('/registrations?resource_type=COPY', '/registrations?resource_type=LOAN',
                     '/registrations?resource_type=STUDENT&class_name=一班',
                     '/registrations?resource_type=COPY&copy_code='):
            self.assertEqual(self.client.get(path).status_code, 400)
        for path in ('/registrations?resource_type=COPY&copy_code=007&copy_code=008',
                     '/registrations?resource_type=COPY&copy_code=007&x=1'):
            self.assertEqual(self.client.get(path).status_code, 400)
        self.assertEqual(self.client.get(self.student_path()).status_code, 200)

    def test_field_error_page_keeps_the_declaration_and_the_corrected_resubmit_succeeds(self):
        copy = self.archived_copy()
        form, page = self.reregistration_form(self.copy_path())
        values = dict(form['hidden'], operator_id=str(self.operator.pk), copy_code='007',
                      title='书' * 201, author='新作者', same_entity_ack='true')
        page.close()
        before = self.state()
        response = self.client.post('/copies', values)
        self.assertContains(response, 'value="true"', status_code=400)
        self.assertEqual(self.state(), before)
        # The same page keeps the request id and the declaration, so fixing the
        # field alone must complete the re-registration.
        values['title'] = '新书名'
        self.assertEqual(self.client.post('/copies', values).status_code, 303)
        copy.refresh_from_db()
        self.assertEqual((copy.is_effective, copy.version, copy.title), (True, 3, '新书名'))

    def test_busy_retry_page_keeps_the_declaration_and_the_request(self):
        self.archived_copy()
        form, page = self.reregistration_form(self.copy_path())
        values = dict(form['hidden'], operator_id=str(self.operator.pk), copy_code='007',
                      title='新书名', author='新作者', same_entity_ack='true')
        page.close()
        with patch('catalog.views.execute',
                   side_effect=DomainError('BUSY', '数据库忙', status=503, retryable=True)):
            response = self.client.post('/copies', values)
        self.assertContains(response, 'BUSY', status_code=503)
        self.assertContains(response, 'value="true"', status_code=503)
        self.assertContains(response, values['request_id'], status_code=503)

    def test_reference_helper_and_the_preview_share_one_definition(self):
        from loans.references import effective_references
        with self.assertRaises(ValueError):
            effective_references()
        copy = self.archived_copy()
        student = Student.objects.create(class_name='一班', student_no='008', name='林')
        Loan.objects.create(copy=copy, student=student, borrowed_on=date(2026, 12, 1),
                            due_on=date(2026, 12, 15), status='RETURNED',
                            ended_at=instant(date(2026, 12, 3)), return_condition='GOOD')
        self.assertTrue(effective_references(copy_id=copy.pk))
        snapshot = self.preview(resource_type='COPY', copy_code='007')
        self.assertEqual((snapshot['can_reregister'], snapshot['is_effective']), (False, False))

    def test_re_registration_posts_through_the_ordinary_form_and_redirects_to_the_receipt(self):
        copy = self.archived_copy()
        form, page = self.reregistration_form(self.copy_path())
        self.assertEqual(form['attrs']['action'], '/copies')
        self.assertEqual(loads_object(form['hidden']['expected_versions']),
                         {f'COPY:{copy.pk}': 2})
        values = dict(form['hidden'], operator_id=str(self.operator.pk), copy_code=' 007 ',
                      title=' 新书名 ', author=' 新作者 ', same_entity_ack='true')
        page.close()
        response = self.client.post('/copies', values)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response['Location'], '/requests/' + values['request_id'])
        receipt = self.client.get(response['Location'])
        self.assertContains(receipt, '实体册重新登记成功')
        copy.refresh_from_db()
        self.assertEqual((copy.pk, copy.is_effective, copy.version, copy.title, copy.author),
                         (copy.pk, True, 3, '新书名', '新作者'))
        self.assertEqual(BookCopy.objects.count(), 1)
        operation = Operation.objects.get(kind='REGISTER_COPY', pk=Operation.objects.latest('pk').pk)
        self.assertEqual(loads_object(operation.input)['same_entity_ack'], True)
        # A resend returns the original receipt instead of re-registering.
        self.assertEqual(self.client.post('/copies', values)['Location'], response['Location'])
        self.assertEqual(BookCopy.objects.get().version, 3)

    def test_post_rejects_a_missing_or_non_true_declaration_without_writing(self):
        copy = self.archived_copy()
        form, page = self.reregistration_form(self.copy_path())
        values = dict(form['hidden'], operator_id=str(self.operator.pk), copy_code='007',
                      title='新书名', author='新作者')
        page.close()
        for data in (values, dict(values, same_entity_ack=''), dict(values, same_entity_ack='yes'),
                     dict(values, same_entity_ack='1')):
            with self.subTest(data=data.get('same_entity_ack')):
                before = self.state()
                response = self.client.post('/copies', data)
                self.assertContains(response, 'INVALID_INPUT', status_code=400)
                self.assertContains(response, '声明', status_code=400)
                self.assertEqual(self.state(), before)
        copy.refresh_from_db()
        self.assertEqual((copy.is_effective, copy.version), (False, 2))

    def test_post_without_operator_keeps_the_request_and_writes_nothing(self):
        copy = self.archived_copy()
        form, page = self.reregistration_form(self.copy_path())
        values = dict(form['hidden'], copy_code='007', title='新书名', author='新作者',
                      same_entity_ack='true')
        page.close()
        before = self.state()
        response = self.client.post('/copies', values)
        self.assertContains(response, 'OPERATOR_REQUIRED', status_code=400)
        self.assertContains(response, values['request_id'], status_code=400)
        self.assertContains(response, 'value="true"', status_code=400)
        self.assertEqual(self.state(), before)
        copy.refresh_from_db()
        self.assertFalse(copy.is_effective)
        values['operator_id'] = str(self.second_operator.pk)
        self.assertEqual(self.client.post('/copies', values).status_code, 303)
        self.assertEqual(Operation.objects.filter(kind='REGISTER_COPY').last().operator_id,
                         self.second_operator.pk)

    def test_student_re_registration_posts_through_the_ordinary_form(self):
        student = self.archived_student()
        form, page = self.reregistration_form(self.student_path())
        self.assertEqual(form['attrs']['action'], '/students')
        values = dict(form['hidden'], operator_id=str(self.operator.pk), class_name='一班',
                      student_no='007', name='新姓名', same_entity_ack='true')
        page.close()
        response = self.client.post('/students', values)
        self.assertEqual(response.status_code, 303)
        self.assertContains(self.client.get(response['Location']), '学生重新登记成功')
        student.refresh_from_db()
        self.assertEqual((student.class_name, student.student_no, student.name,
                          student.is_effective, student.version),
                         ('一班', '007', '新姓名', True, 3))
        self.assertEqual(Student.objects.count(), 1)

    def test_anonymous_invalid_and_expired_sessions_cannot_read_the_archive_or_submit(self):
        copy = self.archived_copy()
        form, page = self.reregistration_form(self.copy_path())
        values = dict(form['hidden'], operator_id=str(self.operator.pk), copy_code='007',
                      title='新书名', author='新作者', same_entity_ack='true')
        page.close()
        for cookie in ('', 'forged-session'):
            anonymous = Client()
            anonymous.cookies['sessionid'] = cookie
            page_response = anonymous.get(self.copy_path())
            self.assertEqual(page_response.status_code, 302)
            self.assertIn('/login', page_response['Location'])
            self.assertNotIn('旧作者', page_response.content.decode())
            api = anonymous.get('/registrations/preview?resource_type=COPY&copy_code=007')
            self.assertEqual(api.status_code, 401)
            self.assertEqual(api.json()['code'], 'AUTH_REQUIRED')
            self.assertNotIn('旧作者', api.content.decode())
            self.assertEqual(anonymous.post('/copies', values).status_code, 302)

        api = self.client.get('/registrations/preview?resource_type=COPY&copy_code=007')
        self.assertEqual(api.status_code, 200)
        self.assertEqual(api.json()['existing_id'], copy.pk)
        self.assertTrue(api.json()['can_reregister'])
        Session.objects.update(expire_date=django_timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.get(self.copy_path()).status_code, 302)
        expired = self.client.get('/registrations/preview?resource_type=COPY&copy_code=007')
        self.assertEqual(expired.status_code, 401)
        self.assertNotIn('旧作者', expired.content.decode())
        self.assertEqual(self.client.post('/copies', values).status_code, 302)
        copy.refresh_from_db()
        self.assertEqual((copy.is_effective, copy.version), (False, 2))
