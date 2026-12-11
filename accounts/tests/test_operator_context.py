"""Isolated execute double: no production route, business write, audit or receipt."""
from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from unittest.mock import patch
from uuid import UUID, uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.template import Context, RequestContext, Template
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import include, path, resolve, Resolver404
from django.views.decorators.http import require_http_methods

from accounts.clock import beijing_time, server_now
from accounts.forms import OperatorSelectionForm
from accounts.guards import AuthenticationRequired
from accounts.models import Operator
from accounts.operator_context import (
    OperatorRequired, build_operator_context, snapshot_identity,
)
from accounts.tests.test_auth import FormParser


def execute(command_name, payload, context):
    """The shared command signature, exercised only by this test double."""
    # Real execute in 1.3 must own this transaction, time and snapshot ordering.
    with transaction.atomic(using='default'):
        instant = server_now()
        return snapshot_identity(context, server_time=instant)


@require_http_methods(['GET', 'POST'])
def isolated_command(request):
    if request.method == 'GET':
        html = Template('<form method="post" action="/test-command">{% csrf_token %}'
                        '{% include "accounts/_operator_field.html" %}</form>')
        return HttpResponse(html.render(RequestContext(request, {'form': OperatorSelectionForm()})))
    try:
        context = build_operator_context(request, request_id=str(uuid4()), expected_versions={'COPY:1': 2})
        snapshot = execute('TEST_ONLY', {}, context)
    except (AuthenticationRequired, OperatorRequired) as exc:
        return JsonResponse({'code': exc.code, 'field_errors': exc.field_errors,
                             'retryable': exc.retryable,
                             'blocking_operation_ids': exc.blocking_operation_ids}, status=400)
    return JsonResponse({'account_id': snapshot.account_id, 'operator_id': snapshot.operator_id,
                         'name': snapshot.operator_name, 'student_no': snapshot.operator_student_no,
                         'occurred_at': snapshot.occurred_at.isoformat()})


urlpatterns = [path('test-command', isolated_command), path('', include('accounts.urls'))]


class SelectParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.select = None
        self.options = []

    def handle_starttag(self, tag, attrs):
        if tag == 'select':
            self.select = dict(attrs)
        elif tag == 'option':
            self.options.append(dict(attrs))


@override_settings(ROOT_URLCONF=__name__)
class OperatorContextTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.account = get_user_model().objects.create_user('shared', password='test-password')
        cls.first = Operator.objects.create(name='模拟甲', student_no='007')
        cls.second = Operator.objects.create(name='模拟乙', student_no='008')

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.account)

    def rendered_form(self, client=None):
        response = (client or self.client).get('/test-command')
        parser = FormParser()
        parser.feed(response.content.decode())
        return parser.forms[0]

    def request_context(self, data=None, account=None, versions=None):
        request = RequestFactory().post('/', data or {})
        request.user = self.account if account is None else account
        return build_operator_context(request, request_id=str(uuid4()),
                                      expected_versions=versions if versions is not None else {'COPY:1': 2})

    def test_rendered_field_has_no_default_and_submits_actual_csrf_and_identity(self):
        response = self.client.get('/test-command')
        parser = SelectParser()
        parser.feed(response.content.decode())
        self.assertEqual(parser.select['name'], 'operator_id')
        self.assertIn('required', parser.select)
        self.assertEqual(parser.options[0]['value'], '')
        self.assertIn('selected', parser.options[0])
        self.assertTrue(all('selected' not in option for option in parser.options[1:]))
        self.assertContains(response, '模拟甲（007）')
        form = self.rendered_form()
        response = self.client.post(form['attrs']['action'], dict(form['hidden'], operator_id=self.first.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['student_no'], '007')

    def test_invalid_ids_never_call_execute_and_do_not_write(self):
        inactive = Operator.objects.create(name='停用模拟', student_no='009', active=False)
        form = self.rendered_form()
        before = list(Operator.objects.values())
        for invalid in [None, '', 'abc', '1.0', '-1', '0', '99999', str(inactive.pk),
                        '9' * 5000, '１２', ' 1 ', ['1', '2']]:
            with self.subTest(invalid=invalid), patch(__name__ + '.execute') as downstream:
                values = dict(form['hidden'])
                if invalid is not None:
                    values['operator_id'] = invalid
                response = self.client.post('/test-command', values)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json(), {
                    'code': 'OPERATOR_REQUIRED',
                    'field_errors': {'operator_id': ['请显式选择有效的实际管理员。']},
                    'retryable': False, 'blocking_operation_ids': [],
                })
                downstream.assert_not_called()
                self.assertEqual(before, list(Operator.objects.values()))

    def test_bound_operator_field_partial_renders_required_and_invalid_choice_errors(self):
        inactive = Operator.objects.create(name='停用模拟', student_no='009', active=False)
        partial = Template('{% include "accounts/_operator_field.html" %}')
        for data, message in [({}, '请选择实际管理员。'),
                              ({'operator_id': inactive.pk}, '请选择有效的实际管理员。')]:
            with self.subTest(data=data):
                form = OperatorSelectionForm(data)
                self.assertFalse(form.is_valid())
                rendered = partial.render(Context({'form': form}))
                self.assertIn(message, rendered)
                self.assertIn('name="operator_id"', rendered)
                self.assertIn('class="errorlist"', rendered)

    def test_authentication_precedes_identity_and_logout_rejects_stale_cookie(self):
        form = self.rendered_form()
        old_cookie = self.client.cookies['sessionid'].value
        response = self.client.post('/logout', form['hidden'])
        self.assertEqual(response.status_code, 302)
        self.client.cookies['sessionid'] = old_cookie
        form = self.rendered_form()
        with patch(__name__ + '.execute') as downstream:
            for data in [{}, {'operator_id': self.first.pk}]:
                response = self.client.post('/test-command', dict(form['hidden'], **data))
                self.assertEqual(response.json()['code'], 'AUTH_REQUIRED')
            downstream.assert_not_called()
        with self.assertRaises(AuthenticationRequired):
            self.request_context({'operator_id': 'bad'}, account=AnonymousUser())

    def test_csrf_missing_and_forged_tokens_do_not_call_execute(self):
        self.rendered_form()
        with patch(__name__ + '.execute') as downstream:
            for data in [{'operator_id': self.first.pk},
                         {'operator_id': self.first.pk, 'csrfmiddlewaretoken': 'a' * 64}]:
                self.assertEqual(self.client.post('/test-command', data).status_code, 403)
            downstream.assert_not_called()

    def test_two_windows_same_session_keep_explicit_identity_and_ignore_forged_snapshot(self):
        second_window = Client(enforce_csrf_checks=True)
        second_window.cookies = self.client.cookies.copy()
        forms = [self.rendered_form(), self.rendered_form(second_window)]
        before = dict(self.client.session)
        instant = datetime(2026, 12, 10, 16, 1, tzinfo=timezone.utc)
        request_ids = [str(uuid4()), str(uuid4())]
        with patch(__name__ + '.server_now', return_value=instant), patch(
            __name__ + '.execute', wraps=execute,
        ) as downstream, patch(__name__ + '.uuid4', side_effect=request_ids):
            for client, form, operator in zip([self.client, second_window], forms, [self.first, self.second]):
                result = client.post('/test-command', dict(form['hidden'], operator_id=operator.pk,
                    account_id=9999, name='伪造', student_no='伪造', occurred_at='1900-01-01')).json()
                self.assertEqual(result, {'account_id': self.account.pk, 'operator_id': operator.pk,
                    'name': operator.name, 'student_no': operator.student_no, 'occurred_at': instant.isoformat()})
            self.assertEqual(downstream.call_count, 2)
            for call, operator, request_id in zip(downstream.call_args_list, [self.first, self.second], request_ids):
                self.assertEqual(call.args[:2], ('TEST_ONLY', {}))
                context = call.args[2]
                self.assertEqual(context.account.pk, self.account.pk)
                self.assertEqual(context.operator_id, operator.pk)
                self.assertEqual(context.request_id, request_id)
                self.assertEqual(str(UUID(context.request_id)), request_id)
                self.assertEqual(context.expected_versions, {'COPY:1': 2})
        self.assertEqual(before, dict(self.client.session))
        self.assertEqual(before, dict(second_window.session))

    def test_context_and_snapshot_are_immutable_and_recheck_active_candidate(self):
        versions = {'COPY:1': 2}
        context = self.request_context({'operator_id': self.first.pk}, versions=versions)
        versions['COPY:1'] = 8
        self.assertEqual(context.expected_versions['COPY:1'], 2)
        with self.assertRaises(TypeError):
            context.expected_versions['COPY:1'] = 9
        with self.assertRaises(FrozenInstanceError):
            context.operator_id = self.second.pk
        instant = server_now()
        snapshot = snapshot_identity(context, server_time=instant)
        self.assertIs(snapshot.occurred_at, instant)
        with self.assertRaises(FrozenInstanceError):
            snapshot.operator_name = 'changed'
        Operator.objects.filter(pk=self.first.pk).update(name='变更后的模拟姓名', active=False)
        self.assertEqual(snapshot.operator_name, '模拟甲')
        with self.assertRaises(OperatorRequired):
            snapshot_identity(context, server_time=instant)

    def test_snapshot_rejects_deleted_operator_or_inactive_account(self):
        context = self.request_context({'operator_id': self.first.pk})
        Operator.objects.filter(pk=self.first.pk).delete()
        with self.assertRaises(OperatorRequired):
            snapshot_identity(context, server_time=server_now())
        self.account.is_active = False
        try:
            with self.assertRaises(AuthenticationRequired):
                snapshot_identity(context, server_time=server_now())
        finally:
            self.account.is_active = True

    def test_snapshot_reloads_account_after_database_deactivation(self):
        context = self.request_context({'operator_id': self.first.pk})
        get_user_model().objects.filter(pk=self.account.pk).update(is_active=False)
        self.assertTrue(context.account.is_active)
        with self.assertRaises(AuthenticationRequired) as error:
            snapshot_identity(context, server_time=server_now())
        self.assertEqual(error.exception.code, 'AUTH_REQUIRED')

    def test_snapshot_reloads_account_after_database_deletion(self):
        context = self.request_context({'operator_id': self.first.pk})
        account_id = self.account.pk
        get_user_model().objects.filter(pk=account_id).delete()
        self.assertEqual(context.account.pk, account_id)
        self.assertTrue(context.account.is_active)
        with self.assertRaises(AuthenticationRequired) as error:
            snapshot_identity(context, server_time=server_now())
        self.assertEqual(error.exception.code, 'AUTH_REQUIRED')

    def test_server_clock_is_aware_utc_and_beijing_crosses_date(self):
        now = server_now()
        self.assertEqual(now.utcoffset(), timedelta(0))
        instant = datetime(2026, 12, 10, 16, 1, tzinfo=timezone.utc)
        local = beijing_time(instant)
        self.assertEqual(local.isoformat(), '2026-12-11T00:01:00+08:00')
        context = self.request_context({'operator_id': self.first.pk})
        with self.assertRaises(ValueError):
            snapshot_identity(context, server_time=datetime(2026, 12, 10))

    def test_test_double_is_not_registered_in_production(self):
        with override_settings(ROOT_URLCONF='config.urls'):
            with self.assertRaises(Resolver404):
                resolve('/test-command')
