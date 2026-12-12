from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

from django.conf import settings
from django.test import SimpleTestCase


class BorrowMigrationTests(SimpleTestCase):
    def test_populated_e1_copy_upgrade_and_borrow_across_processes(self):
        with tempfile.TemporaryDirectory(prefix='borrow-upgrade-') as directory:
            source=Path(directory)/'e1.sqlite3';target=Path(directory)/'upgraded.sqlite3'
            env=dict(os.environ,LIBRARY_DATABASE_PATH=str(source),PYTHONIOENCODING='utf-8')
            def run(*args,environment=env):
                return subprocess.run([sys.executable,*args],cwd=settings.BASE_DIR,env=environment,
                    check=True,capture_output=True,text=True,encoding='utf-8',timeout=60).stdout
            for app in ['auth','accounts','sessions','library_core','catalog','students']:
                run('manage.py','migrate',app,'--noinput')
            bootstrap="""import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
import django
django.setup()
from django.contrib.auth import get_user_model
from accounts.models import Operator
from accounts.operator_context import OperatorContext
from library_core.commands import execute
from uuid import uuid4
account=get_user_model().objects.create_user('baseline')
operator=Operator.objects.create(name='模拟管理员',student_no='007')
ctx=OperatorContext(account,operator.pk,str(uuid4()),{})
execute('REGISTER_COPY',{'copy_code':'007','title':'模拟原图书','author':'模拟'},ctx)
ctx=OperatorContext(account,operator.pk,str(uuid4()),{})
execute('REGISTER_STUDENT',{'class_name':'一班','student_no':'007','name':'模拟原学生'},ctx)
"""
            run('-c',bootstrap)
            tables=['auth_user','accounts_operator','catalog_bookcopy','students_student','library_core_operation','library_core_operationresource','library_core_requestreceipt']
            def rows(path):
                with closing(sqlite3.connect(path)) as db:
                    return {table:db.execute('SELECT * FROM '+table+' ORDER BY id').fetchall() for table in tables}
            before=rows(source);fingerprint=hashlib.sha256(source.read_bytes()).hexdigest()
            with closing(sqlite3.connect(source)) as src,closing(sqlite3.connect(target)) as dst:src.backup(dst)
            upgraded=dict(env,LIBRARY_DATABASE_PATH=str(target))
            run('manage.py','migrate','--noinput',environment=upgraded)
            run('manage.py','migrate','--check',environment=upgraded)
            self.assertEqual(rows(target),before)
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),fingerprint)
            borrow="""import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
import django
django.setup()
from django.contrib.auth import get_user_model
from accounts.models import Operator
from accounts.operator_context import OperatorContext
from library_core.commands import execute
from library_core.serialization import dumps
from uuid import uuid4
account=get_user_model().objects.get()
ctx=OperatorContext(account,Operator.objects.get().pk,str(uuid4()),{'COPY:1':1,'STUDENT:1':1})
print(dumps(execute('BORROW',{'copy_id':1,'student_id':1},ctx)))
"""
            result=json.loads(run('-c',borrow,environment=upgraded).strip())
            # A new interpreter reads the committed facts and replays the original request.
            restarted=borrow.replace('str(uuid4())',repr(result['request_id']))
            self.assertEqual(json.loads(run('-c',restarted,environment=upgraded).strip()),result)
            with closing(sqlite3.connect(target)) as db:
                self.assertEqual(db.execute('SELECT status,renew_count,version FROM loans_loan').fetchall(),[('ACTIVE',0,1)])
                self.assertEqual(db.execute('SELECT count(*) FROM library_core_operation').fetchone()[0],3)
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),fingerprint)
            print('BORROW_UPGRADE_RESTART '+json.dumps({'source_sha256':fingerprint,'preserved_tables':tables,'borrow_receipt':result,'fresh_process_replay':'OK'},ensure_ascii=False))
