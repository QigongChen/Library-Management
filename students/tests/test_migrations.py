"""Only temporary baseline/fresh DBs, never the demonstration database."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from django.conf import settings
from django.test import SimpleTestCase


class StudentMigrationTests(SimpleTestCase):
    def test_catalog_baseline_copy_upgrade_and_fresh_database(self):
        with tempfile.TemporaryDirectory(prefix='student-upgrade-') as directory:
            source_path = Path(directory) / 'baseline.sqlite3'
            env = dict(os.environ, LIBRARY_DATABASE_PATH=str(source_path), PYTHONIOENCODING='utf-8')
            def run(*args, environment=env):
                return subprocess.run([sys.executable, *args], cwd=settings.BASE_DIR, env=environment, capture_output=True, text=True, encoding='utf-8', check=True, timeout=60)
            for app in ('auth','accounts','sessions','library_core','catalog'):
                run('manage.py','migrate',app,'--noinput')
            setup = """import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
import django
django.setup()
from django.contrib.auth import get_user_model
from accounts.models import Operator
from accounts.operator_context import OperatorContext
from library_core.commands import execute
from uuid import uuid4
account = get_user_model().objects.create_user('baseline')
operator = Operator.objects.create(name='原模拟管理员', student_no='007')
execute('REGISTER_COPY', {'copy_code':'007','title':'原模拟图书','author':'模拟作者'}, OperatorContext(account,operator.pk,str(uuid4()),{}))
"""
            run('-c',setup)
            def rows(path):
                with closing(sqlite3.connect(path)) as db:
                    return {table:db.execute('SELECT * FROM '+table+' ORDER BY id').fetchall() for table in ['auth_user','accounts_operator','catalog_bookcopy','library_core_operation','library_core_operationresource','library_core_requestreceipt']}
            before = rows(source_path)
            fingerprint = hashlib.sha256(source_path.read_bytes()).hexdigest()
            copy_path = Path(directory)/'upgraded.sqlite3'
            with closing(sqlite3.connect(source_path)) as source, closing(sqlite3.connect(copy_path)) as target:
                source.backup(target)
            copied_env = dict(env,LIBRARY_DATABASE_PATH=str(copy_path))
            run('manage.py','migrate','--noinput',environment=copied_env)
            run('manage.py','migrate','--check',environment=copied_env)
            self.assertEqual(rows(copy_path), before)
            self.assertEqual(hashlib.sha256(source_path.read_bytes()).hexdigest(),fingerprint)
            with closing(sqlite3.connect(copy_path)) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM students_student').fetchone()[0],0)
                db.execute("INSERT INTO students_student(class_name,student_no,name,version,is_effective) VALUES ('班','007','模拟学生',1,1)")
                db.commit()
            with closing(sqlite3.connect(source_path)) as db:
                self.assertNotIn('students_student',{r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")})
            fresh_env = dict(env,LIBRARY_DATABASE_PATH=str(Path(directory)/'fresh.sqlite3'))
            run('manage.py','migrate','--noinput',environment=fresh_env)
            run('manage.py','migrate','--check',environment=fresh_env)
            print('STUDENT_UPGRADE baseline_rows_preserved source_sha256='+fingerprint+' fresh_and_copy_migrations=OK')

    def test_original_archive_matches_manifest(self):
        root = settings.BASE_DIR
        manifest = json.loads((root/'_bmad-output/implementation-artifacts/experiment-A-Y-source-manifest.json').read_text(encoding='utf-8'))
        archive = root/manifest['archive']
        self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(),manifest['archive_sha256'])
        with zipfile.ZipFile(archive) as saved:
            self.assertEqual(set(saved.namelist()),{f['path'] for f in manifest['files']})
            for item in manifest['files']:
                self.assertEqual(hashlib.sha256(saved.read(item['path'])).hexdigest(),item['sha256'])

        original = next(f for f in manifest['files'] if f['path']=='students/migrations/0001_initial.py')
        with zipfile.ZipFile(archive) as saved:
            original_text = saved.read(original['path']).decode('utf-8').replace('\r\n', '\n')
        self.assertEqual((root/original['path']).read_text(encoding='utf-8'), original_text)
        print('STUDENT_ARCHIVE files='+str(len(manifest['files']))+' sha256='+manifest['archive_sha256'])

    def test_populated_original_student_schema_upgrade_preserves_values(self):
        with tempfile.TemporaryDirectory(prefix='students-0001-upgrade-') as directory:
            path = Path(directory) / 'original.sqlite3'
            env = dict(os.environ, LIBRARY_DATABASE_PATH=str(path), PYTHONIOENCODING='utf-8')
            def migrate(target):
                subprocess.run([sys.executable, 'manage.py', 'migrate', 'students', target, '--noinput'],
                               cwd=settings.BASE_DIR, env=env, capture_output=True, check=True, timeout=60)
            migrate('0001')
            original = [(17, '一班', '007', '模拟学生甲', 3),
                        (23, '班' * 100, '0008', '模拟学生乙', 9)]
            with closing(sqlite3.connect(path)) as db:
                db.executemany('INSERT INTO students_student(id,class_name,student_no,name,version) VALUES (?,?,?,?,?)', original)
                db.commit()
            migrate('0002')
            with closing(sqlite3.connect(path)) as db:
                rows = db.execute('SELECT id,class_name,student_no,name,version,is_effective FROM students_student ORDER BY id').fetchall()
            self.assertEqual(rows, [(*row, 1) for row in original])
            self.assertEqual(len(rows[1][1]), 100)
