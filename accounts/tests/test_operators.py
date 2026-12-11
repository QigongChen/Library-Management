from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.conf import settings
from django.test import SimpleTestCase, TestCase

from accounts.forms import OperatorSelectionForm
from accounts.models import Operator


class InitializeOperatorsTests(TestCase):
    def initialize(self, data=None, raw=None):
        with tempfile.TemporaryDirectory(prefix='library-operators-') as directory:
            path = Path(directory) / 'operators.json'
            path.write_text(raw if raw is not None else json.dumps(data, ensure_ascii=False), encoding='utf-8')
            call_command('init_operators', config=str(path), stdout=StringIO())

    def test_initialization_trims_strings_preserves_zeroes_and_retry_preserves_account(self):
        account = get_user_model().objects.create_user('shared', password='test-password')
        before = account.password
        data = [{'name': ' 模拟甲 ', 'student_no': ' 007 '}, {'name': '模拟乙', 'student_no': '7'}]
        self.initialize(data)
        self.initialize(data)
        self.assertEqual(list(Operator.objects.values_list('name', 'student_no', 'active')),
                         [('模拟甲', '007', True), ('模拟乙', '7', True)])
        account.refresh_from_db()
        self.assertEqual(account.password, before)
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_retry_does_not_reactivate(self):
        Operator.objects.create(name='模拟甲', student_no='001', active=False)
        self.initialize([{'name': '模拟甲', 'student_no': '001'}])
        self.assertFalse(Operator.objects.get().active)

    def test_utf8_bom_config_initializes_successfully(self):
        self.initialize(raw='\ufeff' + json.dumps([{'name': '模拟甲', 'student_no': '007'}]))
        self.assertEqual(list(Operator.objects.values_list('name', 'student_no')), [('模拟甲', '007')])

    def test_escaped_lone_surrogates_reject_entire_batch(self):
        for field in ['name', 'student_no']:
            for surrogate in ['\ud800', '\udfff']:
                candidate = {'name': '模拟乙', 'student_no': '008'}
                candidate[field] = surrogate
                raw = json.dumps([{'name': '模拟甲', 'student_no': '007'}, candidate])
                with self.subTest(field=field, surrogate=repr(surrogate)):
                    with self.assertRaisesMessage(CommandError, f'{field} 必须是有效的 UTF-8 文本。'):
                        self.initialize(raw=raw)
                    self.assertEqual(Operator.objects.count(), 0)

    def test_add_second_candidate_with_new_only_or_existing_plus_new_preserves_old_data(self):
        account = get_user_model().objects.create_user('shared', password='test-password')
        original_password = account.password
        existing = {'name': '模拟甲', 'student_no': '007'}
        addition = {'name': '模拟乙', 'student_no': '008'}
        for config in [[addition], [existing, addition]]:
            with self.subTest(config=config):
                Operator.objects.all().delete()
                old = Operator.objects.create(**existing, active=False)
                self.initialize(config)
                self.initialize(config)
                self.assertEqual(Operator.objects.count(), 2)
                old.refresh_from_db()
                self.assertEqual((old.name, old.student_no, old.active), ('模拟甲', '007', False))
                new = Operator.objects.get(student_no='008')
                self.assertEqual((new.name, new.active), ('模拟乙', True))
                account.refresh_from_db()
                self.assertEqual(account.password, original_password)
                self.assertEqual(get_user_model().objects.count(), 1)

    def test_bad_configs_reject_entire_batch(self):
        good = {'name': '模拟甲', 'student_no': '001'}
        invalid = [[], [good] * 3, {}, None,
                   [good, {'name': '乙', 'student_no': ' 001 '}],
                   [good, {'name': '乙', 'student_no': '002', 'active': True}],
                   [good, {'name': '', 'student_no': '002'}],
                   [good, {'name': ' \t ', 'student_no': '002'}],
                   [good, {'name': '乙' * 101, 'student_no': '002'}],
                   [good, {'name': '乙', 'student_no': '2' * 33}],
                   [good, {'name': '乙', 'student_no': 2}],
                   [good, {'name': '乙', 'student_no': ' '}], [good, {}], [good, None]]
        for data in invalid:
            with self.subTest(data=data), self.assertRaises(CommandError):
                self.initialize(data)
            self.assertEqual(Operator.objects.count(), 0)

    def test_lengths_at_limits_are_valid(self):
        self.initialize([{'name': '甲' * 100, 'student_no': '0' * 32}])
        self.assertEqual(len(Operator.objects.get().student_no), 32)

    def test_conflicting_old_data_does_not_partially_create(self):
        old = Operator.objects.create(name='旧甲', student_no='001')
        with self.assertRaises(CommandError):
            self.initialize([{'name': '新乙', 'student_no': '002'}, {'name': '改名', 'student_no': '001'}])
        self.assertEqual(list(Operator.objects.values_list('pk', 'name')), [(old.pk, '旧甲')])

    def test_existing_and_new_total_includes_inactive(self):
        Operator.objects.create(name='甲', student_no='001', active=False)
        Operator.objects.create(name='乙', student_no='002')
        with self.assertRaises(CommandError):
            self.initialize([{'name': '丙', 'student_no': '003'}])
        self.assertEqual(Operator.objects.count(), 2)

    def test_invalid_file_and_json(self):
        for raw in ['not json', '[{"name":"甲","name":"乙","student_no":"1"}]']:
            with self.subTest(raw=raw), self.assertRaises(CommandError):
                self.initialize(raw=raw)
        with self.assertRaises(CommandError):
            call_command('init_operators', config='missing-operators.json', stdout=StringIO())
        with patch('accounts.management.commands.init_operators.Path.read_text', side_effect=UnicodeError):
            with self.assertRaises(CommandError):
                call_command('init_operators', config='invalid-utf8.json', stdout=StringIO())
        self.assertEqual(Operator.objects.count(), 0)

    def test_form_only_lists_active_candidates_and_requires_explicit_choice(self):
        active = Operator.objects.create(name='模拟甲', student_no='001')
        inactive = Operator.objects.create(name='模拟乙', student_no='002', active=False)
        form = OperatorSelectionForm()
        self.assertIsNone(form['operator_id'].value())
        self.assertEqual(list(form.fields['operator_id'].choices), [('', '请选择实际管理员'), (active.pk, str(active))])
        self.assertFalse(OperatorSelectionForm({}).is_valid())
        self.assertFalse(OperatorSelectionForm({'operator_id': inactive.pk}).is_valid())
        bound = OperatorSelectionForm({'operator_id': active.pk})
        self.assertTrue(bound.is_valid())
        self.assertEqual(bound.cleaned_data['operator_id'].pk, active.pk)


class OperatorFileDatabaseTests(SimpleTestCase):
    def test_empty_file_migration_and_repeat_initialization(self):
        with tempfile.TemporaryDirectory(prefix='library-operators-file-') as directory:
            database = Path(directory) / 'isolated.sqlite3'
            config = Path(directory) / 'operators.json'
            config.write_text(json.dumps([{'name': '模拟甲', 'student_no': '007'},
                                          {'name': '模拟乙', 'student_no': '008'}]), encoding='utf-8')
            env = dict(os.environ, LIBRARY_DATABASE_PATH=str(database),
                       DJANGO_SETTINGS_MODULE='config.settings', PYTHONIOENCODING='utf-8')
            script = '''
import os
import django
django.setup()
from django.core.management import call_command
from django.contrib.auth import get_user_model
from django.db import connection
from accounts.models import Operator
call_command('migrate', interactive=False, verbosity=0)
account = get_user_model().objects.create_user('isolated', password='Isolated-test!76')
original_password = account.password
call_command('init_operators', config=os.environ['OPERATOR_CONFIG'])
Operator.objects.filter(student_no='007').update(active=False)
call_command('init_operators', config=os.environ['OPERATOR_CONFIG'])
assert Operator.objects.count() == 2
assert not Operator.objects.get(student_no='007').active
account.refresh_from_db()
assert account.password == original_password
assert get_user_model().objects.count() == 1
assert connection.settings_dict['OPTIONS']['transaction_mode'] == 'IMMEDIATE'
assert connection.settings_dict['NAME'].samefile(os.environ['LIBRARY_DATABASE_PATH'])
print('FILE_DATABASE_OK: migration, 2 candidates, retry, inactive flag, account/password unchanged')
'''
            env['OPERATOR_CONFIG'] = str(config)
            result = subprocess.run([sys.executable, '-c', script], cwd=settings.BASE_DIR,
                                    env=env, capture_output=True, text=True, encoding='utf-8', timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('FILE_DATABASE_OK', result.stdout)
            self.assertTrue(database.is_file())
