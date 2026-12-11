from unittest.mock import patch
from uuid import UUID, uuid4

from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.test import Client, TransactionTestCase
from django.utils import timezone
from datetime import datetime, timedelta, timezone as datetime_timezone

from accounts.models import Operator
from accounts.tests.test_auth import FormParser
from students.models import Student
from library_core.errors import DomainError
from library_core.models import Operation, RequestReceipt


class StudentViewTests(TransactionTestCase):
    databases = {'default', 'read'}

    def setUp(self):
        self.account = get_user_model().objects.create_user('html-shared')
        self.first = Operator.objects.create(name='模拟甲', student_no='007')
        self.second = Operator.objects.create(name='模拟乙', student_no='008')
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.account)

    def form(self, client=None):
        response = (client or self.client).get('/students')
        self.assertEqual(response.status_code, 200)
        parser = FormParser()
        parser.feed(response.content.decode())
        return parser.forms[0]

    def values(self, form=None, **changes):
        form = form or self.form()
        return dict(form['hidden'], operator_id=str(self.first.pk), class_name=' 007 ',
                    student_no=' 测试书 ', name=' 模拟作者 ', **changes)

    def test_rendered_form_csrf_identity_hidden_fields_and_navigation(self):
        response = self.client.get('/students')
        self.assertContains(response, '请选择实际管理员')
        self.assertContains(response, '去除首尾空白后最多64字符')
        self.assertNotContains(response, 'name="name" maxlength=')
        form = self.form()
        self.assertEqual(form['attrs'], {'method': 'post', 'action': '/students'})
        self.assertEqual(str(UUID(form['hidden']['request_id'])), form['hidden']['request_id'])
        self.assertEqual(form['hidden']['expected_versions'], '{}')
        self.assertContains(self.client.get('/'), '登记与查询学生')
        response = self.client.post('/students', self.values(form))
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response['Location'], '/requests/' + form['hidden']['request_id'])
        receipt = self.client.get(response['Location'])
        self.assertContains(receipt, '学生登记成功')
        self.assertContains(receipt, '开始新登记')
        self.assertIn('no-store', receipt['Cache-Control'])
        self.assertEqual(Operation.objects.get().operator_student_no, '007')

    def test_display_fixed_beijing_time_and_midnight_under_utc_settings(self):
        instant = datetime(2026, 12, 10, 16, 1, tzinfo=datetime_timezone.utc)
        with patch('library_core.queries.server_now', return_value=instant):
            response = self.client.get('/students')
        self.assertContains(response, '2026-12-11 00:01:00（北京时间）')
        self.assertNotContains(response, '2026-12-10 16:01:00')
        self.assertEqual(response.context['listing']['today'], '2026-12-11')


    def test_retry_same_form_returns_same_receipt_and_conflict_keeps_id_no_list(self):
        values = self.values()
        first = self.client.post('/students', values)
        self.assertEqual(self.client.post('/students', values)['Location'], first['Location'])
        with patch('students.views.query') as listing:
            response = self.client.post('/students', dict(values, student_no='另一书名'))
            listing.assert_not_called()
        self.assertContains(response, 'IDEMPOTENCY_CONFLICT', status_code=409)
        self.assertContains(response, values['request_id'], status_code=409)
        self.assertNotContains(response, '查询学生</h2>', status_code=409)
        self.assertEqual((Student.objects.count(), RequestReceipt.objects.count()), (1, 1))


    def test_missing_invalid_operator_csrf_and_extra_fields_have_no_side_effect(self):
        values = self.values()
        for data in [dict(values, operator_id=''), dict(values, operator_id='999999'),
                     dict(values, operator_id=[self.first.pk, self.second.pk])]:
            response = self.client.post('/students', data)
            self.assertContains(response, 'OPERATOR_REQUIRED', status_code=400)
        for data in [{key: value for key, value in values.items() if key != 'csrfmiddlewaretoken'},
                     dict(values, csrfmiddlewaretoken='a' * 64)]:
            self.assertEqual(self.client.post('/students', data).status_code, 403)
        for data in [dict(values, account_id=999), dict(values, class_name=['007', '008']),
                     dict(values, expected_versions='[]'), dict(values, request_id='/malformed')]:
            self.assertEqual(self.client.post('/students', data).status_code, 400)
        self.assertEqual(Student.objects.count(), 0)
        self.assertEqual(Operation.objects.count(), 0)

    def test_anonymous_expired_invalid_and_logout_sessions_cannot_read_or_write(self):
        values = self.values()
        receipt_path = self.client.post('/students', values)['Location']
        for cookie in ['', 'forged-session']:
            anonymous = Client()
            anonymous.cookies['sessionid'] = cookie
            for path in ['/students', receipt_path]:
                self.assertEqual(anonymous.get(path).status_code, 302)
            self.assertEqual(anonymous.post('/students', values).status_code, 302)
        Session.objects.update(expire_date=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.get('/students').status_code, 302)
        self.client.force_login(self.account)
        values = self.values()
        old_cookie = self.client.cookies['sessionid'].value
        self.client.post('/logout', {'csrfmiddlewaretoken': values['csrfmiddlewaretoken']})
        self.client.cookies['sessionid'] = old_cookie
        self.assertEqual(self.client.get(receipt_path).status_code, 302)
        self.assertEqual(self.client.post('/students', values).status_code, 302)
        self.assertEqual(Student.objects.count(), 1)

    def test_receipt_account_isolation_unknown_and_filter_validation(self):
        values = self.values()
        path = self.client.post('/students', values)['Location']
        self.assertEqual(self.client.get('/requests/' + str(uuid4())).status_code, 404)
        self.assertEqual(self.client.get('/requests/bad').status_code, 400)
        self.assertEqual(self.client.get(path + '?extra=x').status_code, 400)
        other = get_user_model().objects.create_user('other-html')
        self.client.force_login(other)
        response = self.client.get(path)
        self.assertEqual(response.status_code, 404)
        self.assertNotContains(response, '学生登记成功', status_code=404)

    def test_two_windows_submit_explicit_distinct_identity(self):
        window = Client(enforce_csrf_checks=True)
        window.cookies = self.client.cookies.copy()
        first_form, second_form = self.form(), self.form(window)
        first_values = self.values(first_form)
        second_values = self.values(second_form)
        second_values.update(class_name='008', operator_id=self.second.pk)
        self.assertEqual(self.client.post('/students', first_values).status_code, 303)
        self.assertEqual(window.post('/students', second_values).status_code, 303)
        self.assertEqual(list(Operation.objects.order_by('id').values_list('operator_student_no', flat=True)), ['007', '008'])

    def test_busy_feedback_preserves_request_and_does_not_query_business(self):
        values = self.values()
        with patch('students.views.execute', side_effect=DomainError('BUSY', '请沿用原请求号重试。', status=503, retryable=True)), patch('students.views.query') as listing:
            response = self.client.post('/students', values)
            listing.assert_not_called()
        self.assertContains(response, 'BUSY', status_code=503)
        self.assertContains(response, values['request_id'], status_code=503)



    def test_preexecute_database_faults_use_db_free_retry_form(self):
        import sqlite3
        from django.db import OperationalError, DatabaseError
        from django.db.models.query import QuerySet
        values = self.values()
        cause = sqlite3.OperationalError('secret SQL locked')
        cause.sqlite_errorcode = sqlite3.SQLITE_BUSY
        busy = OperationalError('secret SQL locked')
        busy.__cause__ = cause
        for error, status, code in [(busy, 503, 'BUSY'), (DatabaseError('secret SQL fault'), 500, 'INTERNAL_ERROR')]:
            with patch('students.views.build_operator_context', side_effect=error), patch.object(QuerySet, '__iter__', side_effect=AssertionError('retry must not query choices')), patch('students.views.execute') as execute:
                response = self.client.post('/students', values)
            self.assertContains(response, code, status_code=status)
            self.assertContains(response, values['request_id'], status_code=status)
            self.assertContains(response, 'value=" 007 "', status_code=status)
            self.assertNotContains(response, 'secret SQL', status_code=status)
            execute.assert_not_called()
        # A field clean failure can also occur after identity prechecks.
        with patch('students.forms.StudentForm.is_valid', side_effect=busy), patch('students.views.execute') as execute:
            self.assertEqual(self.client.post('/students', values).status_code, 503)
            execute.assert_not_called()
        self.assertFalse(Student.objects.exists())
        self.assertFalse(Operation.objects.exists())

    def test_receipt_notfound_and_transient_failure_keep_same_get_retry(self):
        from library_core.serialization import request_uuid
        values = self.values()
        path = '/requests/' + request_uuid(values['request_id'])
        response = self.client.get(path)
        self.assertContains(response, values['request_id'], status_code=404)
        self.assertContains(response, 'href="' + path + '"', status_code=404)
        self.assertContains(response, '开始独立的新登记', status_code=404)
        self.client.post('/students', values)
        with patch('catalog.views.query', side_effect=DomainError('INTERNAL_ERROR', '查询未完成', status=500)):
            response = self.client.get(path)
            self.assertContains(response, 'href="' + path + '"', status_code=500)
        self.assertContains(self.client.get(path), '学生登记成功')

    def test_exclusive_lock_before_context_returns_original_form_without_execute(self):
        import sqlite3
        from django.db import connections
        from accounts.operator_context import build_operator_context
        values = self.values()
        holder = sqlite3.connect(connections['default'].settings_dict['NAME'], timeout=0)
        def lock_then_context(*args, **kwargs):
            holder.execute('BEGIN EXCLUSIVE')
            return build_operator_context(*args, **kwargs)
        try:
            with patch('students.views.build_operator_context', side_effect=lock_then_context), patch('students.views.execute') as execute:
                response = self.client.post('/students', values)
            self.assertContains(response, 'BUSY', status_code=503)
            self.assertContains(response, values['request_id'], status_code=503)
            self.assertContains(response, 'value=" 007 "', status_code=503)
            execute.assert_not_called()
        finally:
            holder.rollback()
            holder.close()
        self.assertFalse(Student.objects.exists())


    def test_real_pagination_links_filters_and_loan_projection_labels(self):
        from html.parser import HTMLParser
        from urllib.parse import parse_qs, urlparse
        from datetime import date
        students = [Student.objects.create(class_name='一班', student_no=str(i), name='模拟同名') for i in range(3)]
        class Links(HTMLParser):
            def __init__(parser):
                super().__init__(); parser.links = []
            def handle_starttag(parser, tag, attrs):
                if tag == 'a': parser.links.append(dict(attrs).get('href'))
        url = '/students?class_name=一班&student_no=&name=同名&page_size=1'
        loans = [{'student_id':students[-1].pk, 'status':'ACTIVE', 'due_on':date(2000,1,1)}]
        pages = []
        with patch('students.policies.loan_projection_source', return_value=loans):
            for student in reversed(students):
                response = self.client.get(url)
                self.assertEqual(response.context['listing']['items'][0]['student_id'], student.pk)
                pages.append(response)
                parser = Links(); parser.feed(response.content.decode())
                next_url = response.context['next_url']
                if next_url:
                    self.assertIn(next_url, parser.links)
                    filters = parse_qs(urlparse(next_url).query, keep_blank_values=True)
                    self.assertEqual((filters['class_name'],filters['student_no'],filters['name'],filters['page_size']), (['一班'],[''],['同名'],['1']))
                    url = '/students' + next_url
        self.assertContains(pages[0], '<td>1</td><td>有逾期</td>')
        self.assertContains(pages[1], '<td>0</td><td>无逾期</td>')
        self.assertIsNone(pages[0].context['previous_url'])
        self.assertIsNone(pages[-1].context['next_url'])
        previous = pages[-1].context['previous_url']
        parser = Links(); parser.feed(pages[-1].content.decode())
        self.assertIn(previous, parser.links)
        self.assertEqual(self.client.get('/students'+previous).context['listing']['items'][0]['student_id'], students[1].pk)

    def test_fields_errors_and_padded_maximum_inputs_preserve_request(self):
        values = self.values()
        values['name'] = ' '
        response = self.client.post('/students', values)
        self.assertEqual(response.status_code, 400)
        self.assertIn('name', response.context['form'].errors)
        self.assertEqual(response.context['form']['request_id'].value(), values['request_id'])
        self.assertEqual(response.context['form']['class_name'].value(), ' 007 ')
        values.update(class_name=' '+'班'*64+' ',student_no=' '+'0'*32+' ',name=' '+'名'*100+' ')
        self.assertEqual(self.client.post('/students', values).status_code, 303)
        self.assertEqual(self.client.post('/students', dict(values, request_id=str(uuid4()))).status_code, 409)
        self.assertEqual(Student.objects.count(), 1)

    def test_bad_filters_escaped_content_and_late_auth(self):
        Student.objects.create(class_name='班',student_no='007',name='<script>模拟</script>')
        response = self.client.get('/students', {'name':'script'})
        self.assertContains(response, '&lt;script&gt;模拟&lt;/script&gt;')
        self.assertNotContains(response, '<script>模拟</script>')
        for url in ['/students?unknown=x','/students?name=x&name=y','/students?page=0']:
            self.assertEqual(self.client.get(url).status_code, 400)
        values = self.values()
        with patch('students.views.execute', side_effect=DomainError('AUTH_REQUIRED','请先登录。',status=401)):
            self.assertEqual(self.client.post('/students', values)['Location'], '/login?next=/students')
        with patch('students.views.query', side_effect=DomainError('AUTH_REQUIRED','请先登录。',status=401)):
            self.assertEqual(self.client.get('/students')['Location'], '/login?next=/students')

    def test_get_choice_iteration_failure_preserves_query_url_without_retry_db_access(self):
        import sqlite3
        from django.db import DatabaseError, OperationalError
        path = '/students?class_name=%E4%B8%80%E7%8F%AD&name=%E5%90%8C%E5%90%8D&page_size=1'
        cause = sqlite3.OperationalError('private SQL')
        cause.sqlite_errorcode = sqlite3.SQLITE_BUSY
        busy = OperationalError('private SQL'); busy.__cause__ = cause
        for error, status, code in [(busy, 503, 'BUSY'), (DatabaseError('private SQL'), 500, 'INTERNAL_ERROR')]:
            with patch('django.forms.models.ModelChoiceIterator.__iter__', side_effect=error) as choices:
                response = self.client.get(path)
            self.assertTrue(choices.called)
            self.assertContains(response, code, status_code=status)
            self.assertNotContains(response, 'private SQL', status_code=status)
            self.assertEqual(response.context['retry_url'], path)
            self.assertIn(path, self.page_links(response))
            self.assertContains(response, '查询学生', status_code=status)
            self.assertNotContains(response, '查询实体册', status_code=status)
        bad_path = '/students?unknown=keep&name=a&name=b'
        self.assertIn(bad_path, self.page_links(self.client.get(bad_path)))

    @staticmethod
    def page_links(response):
        from html.parser import HTMLParser
        class Links(HTMLParser):
            def __init__(parser):
                super().__init__(); parser.links = []
            def handle_starttag(parser, tag, attrs):
                if tag == 'a': parser.links.append(dict(attrs).get('href'))
        parser = Links(); parser.feed(response.content.decode())
        return parser.links

    @staticmethod
    def retry_form(response):
        from html.parser import HTMLParser
        class Form(HTMLParser):
            def __init__(parser):
                super().__init__(); parser.fields = []; parser.action = None
            def handle_starttag(parser, tag, attrs):
                attrs = dict(attrs)
                if tag == 'form': parser.action = attrs['action']
                if tag == 'input':
                    if attrs.get('name') != 'csrfmiddlewaretoken':
                        assert attrs.get('type') == 'hidden'
                    parser.fields.append((attrs['name'], attrs.get('value', '')))
        parser = Form(); parser.feed(response.content.decode())
        return parser

    def test_failed_actual_retry_form_reposts_exact_original_and_receipt_lookup(self):
        from urllib.parse import urlencode
        from django.db import DatabaseError
        from django.db.models.query import QuerySet
        from library_core.models import OperationResource
        from library_core.serialization import loads_object
        values = self.values()
        values.update(class_name=' 一班 ', student_no=' 007 ', name=' 模拟<同学> ')
        with patch('students.views.build_operator_context', side_effect=DatabaseError('injected')), patch.object(QuerySet, '__iter__', side_effect=AssertionError('retry must be DB-free')):
            response = self.client.post('/students', values)
        self.assertEqual(response.status_code, 500)
        self.assertIn('/requests/' + values['request_id'], self.page_links(response))
        self.assertContains(response, '<dt>班级</dt>', status_code=500)
        self.assertContains(response, '<dt>学号</dt>', status_code=500)
        self.assertContains(response, '<dt>姓名</dt>', status_code=500)
        for internal in ('operator_id', 'request_id', 'expected_versions'):
            self.assertNotContains(response, '<dt>' + internal + '</dt>', status_code=500)
        form = self.retry_form(response)
        submitted = {k:v for k,v in form.fields if k != 'csrfmiddlewaretoken'}
        self.assertEqual(submitted, {k:v for k,v in values.items() if k != 'csrfmiddlewaretoken'})
        result = self.client.post(form.action, urlencode(form.fields), content_type='application/x-www-form-urlencoded')
        self.assertEqual(result.status_code, 303)
        self.assertEqual(result['Location'], '/requests/' + values['request_id'])
        self.assertEqual(tuple(m.objects.count() for m in (Student,Operation,OperationResource,RequestReceipt)), (1,1,1,1))
        operation = Operation.objects.get()
        self.assertEqual(operation.operator_id, int(values['operator_id']))
        self.assertEqual(loads_object(operation.input), {key:values[key] for key in ('class_name','student_no','name')})
        self.assertEqual(self.client.post(form.action, urlencode(form.fields), content_type='application/x-www-form-urlencoded')['Location'], result['Location'])
        self.assertEqual(tuple(m.objects.count() for m in (Student,Operation,OperationResource,RequestReceipt)), (1,1,1,1))

    def test_retry_preserves_duplicate_unknown_and_invalid_uuid_inputs(self):
        from urllib.parse import urlencode
        from django.db import DatabaseError
        values = self.values()
        for extras in [[('unknown','keep')], [('name','second value')], [('request_id','invalid UUID')]]:
            pairs = list(values.items()) + extras
            with patch('students.views.build_operator_context', side_effect=DatabaseError('injected')):
                response = self.client.post('/students', urlencode(pairs), content_type='application/x-www-form-urlencoded')
            form = self.retry_form(response)
            from urllib.parse import parse_qs
            self.assertEqual(parse_qs(urlencode([p for p in form.fields if p[0] != 'csrfmiddlewaretoken']), keep_blank_values=True),
                             parse_qs(urlencode([p for p in pairs if p[0] != 'csrfmiddlewaretoken']), keep_blank_values=True))
            if extras[0][0] == 'request_id':
                self.assertFalse(any('/requests/' in link for link in self.page_links(response)))
            retry = self.client.post(form.action, urlencode(form.fields), content_type='application/x-www-form-urlencoded')
            self.assertEqual(retry.status_code, 400)
            self.assertFalse(Student.objects.exists())
            self.assertFalse(Operation.objects.exists())
            self.assertFalse(RequestReceipt.objects.exists())

    def test_shared_receipt_details_and_recovery_link_destinations(self):
        student = self.client.post('/students', self.values())
        response = self.client.get(student['Location'])
        self.assertContains(response, '学生编号：')
        self.assertNotContains(response, '实体册编号：')
        self.assertIn('/students', self.page_links(response))
        self.assertNotIn('/copies', self.page_links(response))
        parser = FormParser(); parser.feed(self.client.get('/copies').content.decode())
        values = dict(parser.forms[0]['hidden'], operator_id=str(self.first.pk), copy_code='007',title='模拟图书',author='模拟作者')
        copy = self.client.post('/copies', values)
        response = self.client.get(copy['Location'])
        self.assertContains(response, '实体册编号：')
        self.assertNotContains(response, '学生编号：')
        self.assertIn('/copies', self.page_links(response))
        self.assertNotIn('/students', self.page_links(response))
        path = '/requests/' + str(uuid4())
        response = self.client.get(path)
        links = self.page_links(response)
        for expected in (path, '/students', '/copies'):
            self.assertIn(expected, links)
        self.assertEqual(response.status_code, 404)
