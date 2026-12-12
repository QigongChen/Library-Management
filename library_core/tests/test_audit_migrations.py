import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap

from django.conf import settings
from django.test import SimpleTestCase


class AuditMigrationTests(SimpleTestCase):
    def test_upgrade_and_reverse_preserve_existing_audit_rows(self):
        script = textwrap.dedent('''
            import django
            django.setup()
            from django.core.management import call_command
            from django.db import connection, IntegrityError
            from django.contrib.auth import get_user_model
            from accounts.models import Operator
            from accounts.operator_context import OperatorContext
            from library_core.commands import execute
            from uuid import uuid4

            call_command('migrate', verbosity=0, interactive=False)
            call_command('migrate', 'library_core', '0002', verbosity=0, interactive=False)
            account = get_user_model().objects.create_user('upgrade-check')
            operator = Operator.objects.create(name='模拟', student_no='007')
            context = OperatorContext(account, operator.pk, str(uuid4()), {})
            payload = dict(copy_code='007', title='升级验证', author='模拟')
            result = execute('REGISTER_COPY', payload, context)
            with connection.cursor() as cursor:
                cursor.execute('SELECT * FROM library_core_operation')
                before = cursor.fetchall()
            call_command('migrate', 'library_core', verbosity=0, interactive=False)
            with connection.cursor() as cursor:
                cursor.execute('SELECT * FROM library_core_operation')
                assert cursor.fetchall() == before
                cursor.execute("SELECT count(*) FROM sqlite_master WHERE type='trigger'")
                assert cursor.fetchone()[0] == 12
                try:
                    cursor.execute('UPDATE library_core_operation SET id=id')
                except IntegrityError:
                    pass
                else:
                    raise AssertionError('Raw UPDATE must be blocked')
            assert execute('REGISTER_COPY', payload, context) == result
            call_command('migrate', 'library_core', '0002', verbosity=0, interactive=False)
            with connection.cursor() as cursor:
                cursor.execute('UPDATE library_core_operation SET id=id')
                cursor.execute('SELECT * FROM library_core_operation')
                assert cursor.fetchall() == before
            call_command('migrate', 'library_core', verbosity=0, interactive=False)
            assert execute('REGISTER_COPY', payload, context) == result
            print('AUDIT_UPGRADE_REVERSE_OK')
        ''')
        with tempfile.TemporaryDirectory(prefix='audit-upgrade-') as directory:
            environment = dict(os.environ, DJANGO_SETTINGS_MODULE='config.settings',
                               LIBRARY_DATABASE_PATH=str(Path(directory) / 'upgrade.sqlite3'),
                               PYTHONIOENCODING='utf-8')
            result = subprocess.run([sys.executable, '-c', script], cwd=settings.BASE_DIR,
                                    env=environment, capture_output=True, text=True, timeout=90)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('AUDIT_UPGRADE_REVERSE_OK', result.stdout)
