from unittest.mock import patch
from uuid import UUID, uuid4

from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.test import Client, TransactionTestCase
from django.utils import timezone
from datetime import datetime, timedelta, timezone as datetime_timezone

from accounts.models import Operator
from accounts.tests.test_auth import FormParser
from catalog.models import BookCopy
from library_core.errors import DomainError
from library_core.models import Operation, RequestReceipt


class CatalogViewTests(TransactionTestCase):
    databases = {'default', 'read'}

    def setUp(self):
        self.account = get_user_model().objects.create_user('html-shared')
        self.first = Operator.objects.create(name='模拟甲', student_no='007')
        self.second = Operator.objects.create(name='模拟乙', student_no='008')
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.account)

    def form(self, client=None):
        response = (client or self.client).get('/copies')
        self.assertEqual(response.status_code, 200)
        parser = FormParser()
        parser.feed(response.content.decode())
        return parser.forms[0]

    def values(self, form=None, **changes):
        form = form or self.form()
        return dict(form['hidden'], operator_id=str(self.first.pk), copy_code=' 007 ',
                    title=' 测试书 ', author=' 模拟作者 ', **changes)

    def test_rendered_form_csrf_identity_hidden_fields_and_navigation(self):
        response = self.client.get('/copies')
        self.assertContains(response, '请选择实际管理员')
        self.assertContains(response, 'maxlength="64"')
        self.assertContains(response, 'maxlength="200"')
        self.assertContains(response, 'maxlength="100"')
        form = self.form()
        self.assertEqual(form['attrs'], {'method': 'post', 'action': '/copies'})
        self.assertEqual(str(UUID(form['hidden']['request_id'])), form['hidden']['request_id'])
        self.assertEqual(form['hidden']['expected_versions'], '{}')
        self.assertContains(self.client.get('/'), '登记与查询实体册')
        response = self.client.post('/copies', self.values(form))
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response['Location'], '/requests/' + form['hidden']['request_id'])
        receipt = self.client.get(response['Location'])
        self.assertContains(receipt, '实体册登记成功')
        self.assertContains(receipt, '开始新登记')
        self.assertIn('no-store', receipt['Cache-Control'])
        self.assertEqual(Operation.objects.get().operator_student_no, '007')

    def test_display_fixed_beijing_time_and_midnight_under_utc_settings(self):
        instant = datetime(2026, 12, 10, 16, 1, tzinfo=datetime_timezone.utc)
        with patch('library_core.queries.server_now', return_value=instant):
            response = self.client.get('/copies')
        self.assertContains(response, '2026-12-11 00:01:00（北京时间）')
        self.assertNotContains(response, '2026-12-10 16:01:00')
        self.assertEqual(response.context['listing']['today'], '2026-12-11')

    def test_auth_revoked_between_request_and_service_redirects_to_login(self):
        values = self.values()
        with patch('catalog.views.execute', side_effect=DomainError('AUTH_REQUIRED', '请先登录。', status=401)):
            self.assertEqual(self.client.post('/copies', values)['Location'], '/login?next=/copies')
        with patch('catalog.views.query', side_effect=DomainError('AUTH_REQUIRED', '请先登录。', status=401)):
            self.assertEqual(self.client.get('/copies')['Location'], '/login?next=/copies')
            path = '/requests/' + str(uuid4())
            self.assertEqual(self.client.get(path)['Location'], '/login?next=' + path)

    def test_retry_same_form_returns_same_receipt_and_conflict_keeps_id_no_list(self):
        values = self.values()
        first = self.client.post('/copies', values)
        self.assertEqual(self.client.post('/copies', values)['Location'], first['Location'])
        with patch('catalog.views.query') as listing:
            response = self.client.post('/copies', dict(values, title='另一书名'))
            listing.assert_not_called()
        self.assertContains(response, 'IDEMPOTENCY_CONFLICT', status_code=409)
        self.assertContains(response, values['request_id'], status_code=409)
        self.assertNotContains(response, '查询实体册</h2>', status_code=409)
        self.assertEqual((BookCopy.objects.count(), RequestReceipt.objects.count()), (1, 1))

    def test_field_errors_duplicate_and_refresh_preserve_original_request(self):
        values = self.values()
        values['title'] = ' '
        for attempt in range(2):
            with patch('catalog.views.query') as listing:
                response = self.client.post('/copies', values)
                listing.assert_not_called()
            self.assertContains(response, '书名不能为空', status_code=400)
            self.assertEqual(response.context['form']['request_id'].value(), values['request_id'])
            self.assertEqual(response.context['form']['copy_code'].value(), ' 007 ')
        self.assertFalse(BookCopy.objects.exists())
        values['title'] = '有效书名'
        self.assertEqual(self.client.post('/copies', values).status_code, 303)
        response = self.client.post('/copies', dict(values, request_id=str(uuid4())))
        self.assertContains(response, '该册号已登记', status_code=409)
        self.assertEqual(BookCopy.objects.count(), 1)

    def test_missing_invalid_operator_csrf_and_extra_fields_have_no_side_effect(self):
        values = self.values()
        for data in [dict(values, operator_id=''), dict(values, operator_id='999999'),
                     dict(values, operator_id=[self.first.pk, self.second.pk])]:
            response = self.client.post('/copies', data)
            self.assertContains(response, 'OPERATOR_REQUIRED', status_code=400)
        for data in [{key: value for key, value in values.items() if key != 'csrfmiddlewaretoken'},
                     dict(values, csrfmiddlewaretoken='a' * 64)]:
            self.assertEqual(self.client.post('/copies', data).status_code, 403)
        for data in [dict(values, account_id=999), dict(values, copy_code=['007', '008']),
                     dict(values, expected_versions='[]'), dict(values, request_id='/malformed')]:
            self.assertEqual(self.client.post('/copies', data).status_code, 400)
        self.assertEqual(BookCopy.objects.count(), 0)
        self.assertEqual(Operation.objects.count(), 0)

    def test_anonymous_expired_invalid_and_logout_sessions_cannot_read_or_write(self):
        values = self.values()
        receipt_path = self.client.post('/copies', values)['Location']
        for cookie in ['', 'forged-session']:
            anonymous = Client()
            anonymous.cookies['sessionid'] = cookie
            for path in ['/copies', receipt_path]:
                self.assertEqual(anonymous.get(path).status_code, 302)
            self.assertEqual(anonymous.post('/copies', values).status_code, 302)
        Session.objects.update(expire_date=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.get('/copies').status_code, 302)
        self.client.force_login(self.account)
        values = self.values()
        old_cookie = self.client.cookies['sessionid'].value
        self.client.post('/logout', {'csrfmiddlewaretoken': values['csrfmiddlewaretoken']})
        self.client.cookies['sessionid'] = old_cookie
        self.assertEqual(self.client.get(receipt_path).status_code, 302)
        self.assertEqual(self.client.post('/copies', values).status_code, 302)
        self.assertEqual(BookCopy.objects.count(), 1)

    def test_receipt_account_isolation_unknown_and_filter_validation(self):
        values = self.values()
        path = self.client.post('/copies', values)['Location']
        self.assertEqual(self.client.get('/requests/' + str(uuid4())).status_code, 404)
        self.assertEqual(self.client.get('/requests/bad').status_code, 400)
        self.assertEqual(self.client.get(path + '?extra=x').status_code, 400)
        other = get_user_model().objects.create_user('other-html')
        self.client.force_login(other)
        response = self.client.get(path)
        self.assertEqual(response.status_code, 404)
        self.assertNotContains(response, '实体册登记成功', status_code=404)

    def test_two_windows_submit_explicit_distinct_identity(self):
        window = Client(enforce_csrf_checks=True)
        window.cookies = self.client.cookies.copy()
        first_form, second_form = self.form(), self.form(window)
        first_values = self.values(first_form)
        second_values = self.values(second_form)
        second_values.update(copy_code='008', operator_id=self.second.pk)
        self.assertEqual(self.client.post('/copies', first_values).status_code, 303)
        self.assertEqual(window.post('/copies', second_values).status_code, 303)
        self.assertEqual(list(Operation.objects.order_by('id').values_list('operator_student_no', flat=True)), ['007', '008'])

    def test_busy_feedback_preserves_request_and_does_not_query_business(self):
        values = self.values()
        with patch('catalog.views.execute', side_effect=DomainError('BUSY', '请沿用原请求号重试。', status=503, retryable=True)), patch('catalog.views.query') as listing:
            response = self.client.post('/copies', values)
            listing.assert_not_called()
        self.assertContains(response, 'BUSY', status_code=503)
        self.assertContains(response, values['request_id'], status_code=503)

    def test_query_filters_and_escaped_content_no_future_routes(self):
        BookCopy.objects.create(copy_code='007', title='<script>bad</script>', author='模拟作者')
        response = self.client.get('/copies', {'copy_code': '007', 'title': 'script'})
        self.assertContains(response, '&lt;script&gt;bad&lt;/script&gt;')
        self.assertNotContains(response, '<script>bad</script>')
        for url in ['/copies?unknown=x', '/copies?title=x&title=y', '/copies?page=0']:
            self.assertEqual(self.client.get(url).status_code, 400)
        for url in ['/students', '/loans', '/admin/', '/registrations/preview']:
            self.assertEqual(self.client.get(url).status_code, 404)
