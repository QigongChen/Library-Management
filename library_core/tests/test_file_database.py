"""Fresh migration and upgrade of a copied 1.2-shaped file, in new processes."""
import os
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

from django.conf import settings
from django.test import SimpleTestCase


class FileMigrationTests(SimpleTestCase):
    def test_fresh_file_and_prior_schema_copy_upgrade_persist(self):
        with tempfile.TemporaryDirectory(prefix='library-core-migrations-') as directory:
            database = Path(directory) / 'prior.sqlite3'
            env = dict(os.environ, LIBRARY_DATABASE_PATH=str(database), PYTHONIOENCODING='utf-8')

            def run(*arguments, environment=env):
                return subprocess.run([sys.executable, *arguments], cwd=settings.BASE_DIR,
                    env=environment, check=True, capture_output=True, text=True, timeout=60)

            # Build exactly the installed 1.2 schema before shared migration.
            for app in ('accounts', 'auth', 'sessions'):
                run('manage.py', 'migrate', app, '--noinput')
            source = sqlite3.connect(database)
            try:
                source.execute("INSERT INTO accounts_operator(name, student_no, active) VALUES ('模拟', '007', 0)")
                source.commit()
                tables_before = {row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                self.assertNotIn('library_core_operation', tables_before)
                copied = Path(directory) / 'copied.sqlite3'
                target = sqlite3.connect(copied)
                try:
                    source.backup(target)
                finally:
                    target.close()
            finally:
                source.close()
            copied_env = dict(env, LIBRARY_DATABASE_PATH=str(copied))
            run('manage.py', 'migrate', '--noinput', environment=copied_env)
            # Reopen in another process to verify persistence and alias config.
            script = (
                "import os; os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings'); "
                "import django; django.setup(); from accounts.models import Operator; "
                "from library_core.models import Operation; from django.db import connections; "
                "assert list(Operator.objects.values_list('student_no','active')) == [('007',False)]; "
                "assert Operation.objects.count() == 0; "
                "assert connections['read'].settings_dict['NAME'] == connections['default'].settings_dict['NAME']; "
                "cursor=connections['read'].cursor(); cursor.execute('PRAGMA query_only'); "
                "assert cursor.fetchone() == (1,); print('copied upgrade persisted')"
            )
            self.assertIn('copied upgrade persisted', run('-c', script, environment=copied_env).stdout)
            # The source file remains untouched by upgrade.
            with closing(sqlite3.connect(database)) as connection:
                self.assertNotIn('library_core_operation', {row[0] for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")})
            fresh_env = dict(env, LIBRARY_DATABASE_PATH=str(Path(directory) / 'fresh.sqlite3'))
            run('manage.py', 'migrate', '--noinput', environment=fresh_env)
            run('manage.py', 'migrate', '--check', environment=fresh_env)
