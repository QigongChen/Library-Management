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
        self.assertContains(response, '去除首尾空白后最多64字符')
        self.assertNotContains(response, 'name="author" maxlength=')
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
        self.assertContains(self.client.get('/loans'), '选择实体册')
        for url in ['/admin/', '/registrations/preview/query']:
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_padded_full_length_form_submits_without_browser_truncation(self):
        form = self.form()
        response = self.client.get('/copies')
        from html.parser import HTMLParser
        class Inputs(HTMLParser):
            def handle_starttag(parser, tag, attrs):
                attrs = dict(attrs)
                if tag == 'input' and attrs.get('name') in ('copy_code', 'title', 'author'):
                    self.assertNotIn('maxlength', attrs)
        Inputs().feed(response.content.decode())
        values = self.values(form)
        values.update(copy_code=' ' + '0' * 64 + ' ', title=' ' + '书' * 200 + ' ', author=' ' + '人' * 100 + ' ')
        self.assertEqual(self.client.post('/copies', values).status_code, 303)
        copy = BookCopy.objects.get()
        self.assertEqual((len(copy.copy_code), len(copy.title), len(copy.author)), (64, 200, 100))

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
            with patch('catalog.views.build_operator_context', side_effect=error), patch.object(QuerySet, '__iter__', side_effect=AssertionError('retry must not query choices')), patch('catalog.views.execute') as execute:
                response = self.client.post('/copies', values)
            self.assertContains(response, code, status_code=status)
            self.assertContains(response, values['request_id'], status_code=status)
            self.assertContains(response, 'value=" 007 "', status_code=status)
            self.assertNotContains(response, 'secret SQL', status_code=status)
            execute.assert_not_called()
        # A field clean failure can also occur after identity prechecks.
        with patch('catalog.forms.CopyForm.is_valid', side_effect=busy), patch('catalog.views.execute') as execute:
            self.assertEqual(self.client.post('/copies', values).status_code, 503)
            execute.assert_not_called()
        self.assertFalse(BookCopy.objects.exists())
        self.assertFalse(Operation.objects.exists())

    def test_receipt_notfound_and_transient_failure_keep_same_get_retry(self):
        from library_core.serialization import request_uuid
        values = self.values()
        path = '/requests/' + request_uuid(values['request_id'])
        response = self.client.get(path)
        self.assertContains(response, values['request_id'], status_code=404)
        self.assertContains(response, 'href="' + path + '"', status_code=404)
        self.assertContains(response, '开始独立的新登记', status_code=404)
        self.client.post('/copies', values)
        with patch('catalog.views.query', side_effect=DomainError('INTERNAL_ERROR', '查询未完成', status=500)):
            response = self.client.get(path)
            self.assertContains(response, 'href="' + path + '"', status_code=500)
        self.assertContains(self.client.get(path), '实体册登记成功')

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
            with patch('catalog.views.build_operator_context', side_effect=lock_then_context), patch('catalog.views.execute') as execute:
                response = self.client.post('/copies', values)
            self.assertContains(response, 'BUSY', status_code=503)
            self.assertContains(response, values['request_id'], status_code=503)
            self.assertContains(response, 'value=" 007 "', status_code=503)
            execute.assert_not_called()
        finally:
            holder.rollback()
            holder.close()
        self.assertFalse(BookCopy.objects.exists())

    def test_rendered_pagination_preserves_filters_sizes_order_and_labels(self):
        from html.parser import HTMLParser
        from urllib.parse import parse_qs, urlparse
        created = [BookCopy.objects.create(copy_code='007', title='故事' + str(index), author='作者', condition=condition)
                   for index, condition in enumerate(['GOOD'])]
        # Exact copy_code filter limits the page to one record; use the shared
        # empty exact filter with a real title filter for multiple pages.
        created += [BookCopy.objects.create(copy_code=str(index), title='故事' + str(index), author='作者', condition=condition)
                    for index, condition in [(1, 'DAMAGED'), (2, 'LOST')]]
        class Links(HTMLParser):
            links = None
            def __init__(parser):
                super().__init__(); parser.links = []
            def handle_starttag(parser, tag, attrs):
                if tag == 'a':
                    parser.links.append(dict(attrs).get('href'))
        url = '/copies?copy_code=&title=故事&page_size=1'
        pages = []
        for expected in reversed(created):
            response = self.client.get(url)
            pages.append((url, response))
            self.assertEqual(response.context['listing']['items'][0]['copy_id'], expected.pk)
            parser = Links(); parser.feed(response.content.decode())
            next_url = response.context['next_url']
            if next_url:
                self.assertIn(next_url, parser.links)
                filters = parse_qs(urlparse(next_url).query, keep_blank_values=True)
                self.assertEqual((filters['copy_code'], filters['title'], filters['page_size']), ([''], ['故事'], ['1']))
                url = '/copies' + next_url
        self.assertIsNone(pages[0][1].context['previous_url'])
        self.assertIsNone(pages[-1][1].context['next_url'])
        previous = '/copies' + pages[-1][1].context['previous_url']
        parser = Links(); parser.feed(pages[-1][1].content.decode())
        self.assertIn(pages[-1][1].context['previous_url'], parser.links)
        self.assertEqual(self.client.get(previous).context['listing']['items'][0]['copy_id'], created[1].pk)
        for (_, response), condition, label, condition_label in zip(pages, ['LOST', 'DAMAGED', 'GOOD'], ['遗失，不可借', '破损，不可借', '可借'], ['遗失', '破损', '完好']):
            self.assertContains(response, '<td>' + label + '</td>')
            self.assertContains(response, '<td>' + condition_label + '</td>')
            self.assertEqual(response.context['listing']['items'][0]['condition'], condition)
        exact = self.client.get('/copies?copy_code=007&title=故事&page_size=1')
        self.assertEqual(exact.context['listing']['total'], 1)
        self.assertIsNone(exact.context['next_url'])
        self.assertIsNone(exact.context['previous_url'])
