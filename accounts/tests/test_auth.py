from datetime import timedelta
from getpass import GetPassWarning
from html.parser import HTMLParser
from io import StringIO
from unittest.mock import patch
import warnings

from django.contrib.auth import SESSION_KEY, get_user_model
from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.models import Session
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import Client, TestCase, TransactionTestCase
from django.utils import timezone

from accounts.guards import AuthenticationRequired, require_authenticated_account

PASSWORD = 'Library-Test!74-safe'


class FormParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.forms = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'form':
            self.current = {'attrs': attrs, 'hidden': {}}
            self.forms.append(self.current)
        elif tag == 'input' and self.current is not None and attrs.get('type') == 'hidden':
            self.current['hidden'][attrs['name']] = attrs.get('value', '')

    def handle_endtag(self, tag):
        if tag == 'form':
            self.current = None


class AuthenticationTests(TransactionTestCase):
    # File databases really close on response.close(); do not hold a TestCase
    # outer transaction across the static FileResponse's request_finished.
    # 首页自 4.2 起通过 query 读取 read 快照统计，因此需要声明 read 库。
    databases = {'default', 'read'}
    def setUp(self):
        self.account = get_user_model().objects.create_user('shared', password=PASSWORD)
        self.client = Client(enforce_csrf_checks=True)

    def token(self):
        self.client.get('/login')
        return self.client.cookies['csrftoken'].value

    def login(self, **extra):
        return self.client.post('/login', {
            'username': 'shared', 'password': PASSWORD,
            'csrfmiddlewaretoken': self.token(), **extra,
        })

    def test_valid_login_associates_account_and_rotates_session(self):
        session = self.client.session
        session['prelogin'] = True
        session.save()
        old_key = session.session_key
        self.assertRedirects(self.login(), '/')
        self.assertEqual(self.client.session[SESSION_KEY], str(self.account.pk))
        self.assertNotEqual(old_key, self.client.session.session_key)
        self.assertFalse(Session.objects.filter(session_key=old_key).exists())
        response = self.client.get('/')
        self.assertContains(response, '已登录')
        self.assertContains(response, 'shared')
        self.assertIn('no-store', response['Cache-Control'])

    def test_rejected_credentials_do_not_disclose_account_or_echo_password(self):
        errors = []
        for username, password in [('shared', 'bad-secret'), ('unknown', 'bad-secret'),
                                   ('', ''), ('shared', ''), ('', PASSWORD)]:
            response = self.client.post('/login', {
                'username': username, 'password': password,
                'csrfmiddlewaretoken': self.token(),
            })
            self.assertEqual(response.status_code, 200)
            self.assertNotIn(SESSION_KEY, self.client.session)
            if password:
                self.assertNotContains(response, password)
            if username and password:
                errors.append(list(response.context['form'].non_field_errors()))
        self.assertEqual(errors[0], errors[1])

    def test_inactive_account_has_same_generic_rejection(self):
        self.account.is_active = False
        self.account.save()
        response = self.login()
        self.assertContains(response, '账号或密码不正确')
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_login_requires_real_csrf(self):
        self.assertEqual(self.client.post('/login', {
            'username': 'shared', 'password': PASSWORD,
        }).status_code, 403)
        self.assertEqual(self.client.post('/login', {
            'username': 'shared', 'password': PASSWORD,
            'csrfmiddlewaretoken': 'a' * 64,
        }).status_code, 403)

    def test_next_rejects_external_and_accepts_local(self):
        for target in ['https://evil.example/', '//evil.example/', r'/\evil.example/',
                       'javascript:alert(1)']:
            with self.subTest(target=target):
                self.client = Client(enforce_csrf_checks=True)
                self.assertEqual(self.login(next=target)['Location'], '/')
        self.assertEqual(self.login(next='/?from=login')['Location'], '/?from=login')

    def test_anonymous_and_invalid_session_pages_and_direct_guard(self):
        for cookie in ['', 'forged-session-key']:
            self.client.cookies['sessionid'] = cookie
            response = self.client.get('/')
            self.assertRedirects(response, '/login?next=/')
            self.assertNotContains(response, '当前共用账号', status_code=302)
            with self.assertRaises(AuthenticationRequired) as error:
                require_authenticated_account(response.wsgi_request.user)
            self.assertEqual(error.exception.code, 'AUTH_REQUIRED')

    def test_expired_session_rejected_by_page_and_guard(self):
        self.login()
        Session.objects.update(expire_date=timezone.now() - timedelta(seconds=1))
        response = self.client.get('/')
        self.assertRedirects(response, '/login?next=/')
        with self.assertRaises(AuthenticationRequired):
            require_authenticated_account(response.wsgi_request.user)

    def test_logout_methods_csrf_and_cookie_replay(self):
        self.login()
        old_cookie = self.client.cookies['sessionid'].value
        self.assertEqual(self.client.get('/logout').status_code, 405)
        self.assertEqual(self.client.post('/logout').status_code, 403)
        self.assertEqual(self.client.post('/logout', {
            'csrfmiddlewaretoken': 'a' * 64,
        }).status_code, 403)
        self.assertContains(self.client.get('/'), '已登录')
        response = self.client.post('/logout', {
            'csrfmiddlewaretoken': self.client.cookies['csrftoken'].value,
        })
        self.assertRedirects(response, '/login')
        self.assertFalse(Session.objects.filter(session_key=old_cookie).exists())
        self.client.cookies['sessionid'] = old_cookie
        response = self.client.get('/')
        self.assertRedirects(response, '/login?next=/')
        with self.assertRaises(AuthenticationRequired):
            require_authenticated_account(response.wsgi_request.user)

    def test_logout_ignores_post_and_query_next_destinations(self):
        for target in ['/logout', '/?again=true', 'https://evil.example/']:
            for source in ['post', 'query']:
                with self.subTest(target=target, source=source):
                    self.login()
                    data = {'csrfmiddlewaretoken': self.client.cookies['csrftoken'].value}
                    path = '/logout'
                    if source == 'post':
                        data['next'] = target
                    else:
                        from urllib.parse import urlencode
                        path += '?' + urlencode({'next': target})
                    self.assertRedirects(self.client.post(path, data), '/login')
                    self.assertNotIn(SESSION_KEY, self.client.session)

    def test_rendered_home_logout_form_submits_its_actual_csrf_token(self):
        self.login()
        old_cookie = self.client.cookies['sessionid'].value
        parser = FormParser()
        parser.feed(self.client.get('/').content.decode('utf-8'))
        self.assertEqual(len(parser.forms), 1)
        form = parser.forms[0]
        self.assertEqual(form['attrs']['method'].lower(), 'post')
        self.assertEqual(form['attrs']['action'], '/logout')
        response = self.client.post(form['attrs']['action'], form['hidden'])
        self.assertRedirects(response, '/login')
        self.assertFalse(Session.objects.filter(session_key=old_cookie).exists())
        self.client.cookies['sessionid'] = old_cookie
        self.assertRedirects(self.client.get('/'), '/login?next=/')

    def test_direct_guard_contract(self):
        self.assertIs(require_authenticated_account(self.account), self.account)
        for account in [None, AnonymousUser()]:
            with self.assertRaises(AuthenticationRequired) as error:
                require_authenticated_account(account)
            self.assertEqual(error.exception.field_errors, {})
            self.assertEqual(error.exception.blocking_operation_ids, [])
            self.assertFalse(error.exception.retryable)

    def test_no_admin_or_business_routes_and_local_stylesheet(self):
        self.assertRedirects(self.client.get('/copies'), '/login?next=/copies')
        self.assertRedirects(self.client.get('/students'), '/login?next=/students')
        self.assertRedirects(self.client.get('/loans'), '/login?next=/loans')
        for route in ['/admin/']:
            self.assertEqual(self.client.get(route).status_code, 404)
        response = self.client.get('/static/app.css')
        self.assertEqual(response.status_code, 200)
        response.close()


class InitializeAccountTests(TestCase):
    def run_init(self, username='shared', passwords=None):
        with patch('builtins.input', return_value=username), patch(
            'accounts.management.commands.init_account.getpass',
            side_effect=passwords if passwords is not None else [PASSWORD, PASSWORD],
        ) as prompt:
            call_command('init_account', stdout=StringIO())
        return prompt

    def test_initialization_hashes_password_and_creates_only_normal_account(self):
        self.run_init()
        account = get_user_model().objects.get()
        self.assertTrue(account.check_password(PASSWORD))
        self.assertNotEqual(account.password, PASSWORD)
        self.assertFalse(account.is_staff)
        self.assertFalse(account.is_superuser)

    def test_retry_never_prompts_or_overwrites_existing_password(self):
        self.run_init()
        before = get_user_model().objects.get().password
        prompt = self.run_init(passwords=[])
        prompt.assert_not_called()
        self.assertEqual(before, get_user_model().objects.get().password)

    def test_normalized_equivalent_retry_preserves_password(self):
        self.run_init()
        before = get_user_model().objects.get().password
        prompt = self.run_init(username='ｓｈａｒｅｄ', passwords=[])
        prompt.assert_not_called()
        self.assertEqual(get_user_model().objects.count(), 1)
        self.assertEqual(before, get_user_model().objects.get().password)

    def test_noninteractive_password_warning_aborts_before_fallback_input(self):
        def unsafe_prompt(prompt):
            warnings.warn('Cannot control echo on the terminal.', GetPassWarning)
            return input('Password fallback:')

        with patch('builtins.input', return_value='shared') as terminal_input, patch(
            'accounts.management.commands.init_account.getpass', side_effect=unsafe_prompt,
        ):
            with self.assertRaisesMessage(CommandError, '当前终端不能隐藏密码输入'):
                call_command('init_account', stdout=StringIO())
        terminal_input.assert_called_once_with('共用账号名：')
        self.assertEqual(get_user_model().objects.count(), 0)

    def test_invalid_initialization_leaves_no_account(self):
        for name, passwords in [('', []), ('bad name', []),
                                ('shared', ['one', 'two']),
                                ('shared', ['123', '123'])]:
            with self.subTest(name=name, passwords=passwords):
                with self.assertRaises(CommandError):
                    self.run_init(name, passwords)
                self.assertEqual(get_user_model().objects.count(), 0)


class InitializeAccountTransactionTests(TransactionTestCase):
    def test_password_hash_is_computed_before_write_transaction(self):
        original = get_user_model().set_password
        transaction_states = []

        def record_hash(account, password):
            transaction_states.append(connection.in_atomic_block)
            original(account, password)

        with patch('builtins.input', return_value='shared'), patch(
            'accounts.management.commands.init_account.getpass', return_value=PASSWORD,
        ), patch.object(get_user_model(), 'set_password', record_hash):
            call_command('init_account', stdout=StringIO())
        self.assertEqual(transaction_states, [False])
        self.assertTrue(get_user_model().objects.get().check_password(PASSWORD))
