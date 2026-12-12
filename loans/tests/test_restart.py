import http.cookiejar
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.test import SimpleTestCase

from accounts.tests.test_auth import FormParser


class BorrowHttpRestartTests(SimpleTestCase):
    def test_http_registration_receipt_query_persist_after_process_restart(self):
        with tempfile.TemporaryDirectory(prefix='loans-restart-') as directory:
            env = dict(os.environ, LIBRARY_DATABASE_PATH=str(Path(directory) / 'loans.sqlite3'),
                       PYTHONIOENCODING='utf-8')
            base = [sys.executable, str(settings.BASE_DIR / 'manage.py')]
            subprocess.run(base + ['migrate', '--noinput'], cwd=settings.BASE_DIR, env=env,
                           check=True, capture_output=True, timeout=60)
            setup = (
                "import os; os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings'); "
                "import django; django.setup(); from django.contrib.auth import get_user_model; "
                "from accounts.models import Operator; "
                "get_user_model().objects.create_user('restart',password='Student-restart-test!74'); "
                "Operator.objects.create(name='模拟管理员', student_no='007'); "
                "from catalog.models import BookCopy; from students.models import Student; "
                "BookCopy.objects.create(copy_code='007',title='模拟重启图书',author='模拟'); "
                "Student.objects.create(class_name='一班',student_no='007',name='模拟重启学生')"
            )
            subprocess.run([sys.executable, '-c', setup], cwd=settings.BASE_DIR, env=env,
                           check=True, capture_output=True, timeout=30)
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                port = sock.getsockname()[1]
            origin = f'http://127.0.0.1:{port}'
            jar = http.cookiejar.CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

            def get(path):
                with opener.open(origin + path, timeout=3) as response:
                    return response.url, response.read().decode('utf-8')

            def post(path, data):
                token = next(cookie.value for cookie in jar if cookie.name == 'csrftoken')
                data = urllib.parse.urlencode(dict(data, csrfmiddlewaretoken=token)).encode()
                with opener.open(origin + path, data, timeout=3) as response:
                    return response.url, response.read().decode('utf-8')

            def start():
                log = tempfile.TemporaryFile(mode='w+b')
                process = subprocess.Popen(base + ['runserver', f'127.0.0.1:{port}', '--noreload'],
                    cwd=settings.BASE_DIR, env=env, stdout=log, stderr=log)
                process.test_log = log
                deadline = time.monotonic() + 20
                while time.monotonic() < deadline:
                    try:
                        get('/login')
                        return process
                    except (urllib.error.URLError, TimeoutError):
                        if process.poll() is not None:
                            log.seek(0)
                            details = log.read().decode('utf-8', errors='replace')
                            log.close()
                            self.fail(details)
                        time.sleep(.1)
                process.terminate()
                process.wait(timeout=10)
                log.close()
                self.fail('测试服务未就绪')

            def stop(process):
                process.terminate()
                process.wait(timeout=10)
                process.test_log.close()

            process = start()
            try:
                post('/login', {'username': 'restart', 'password': 'Student-restart-test!74'})
                parser = FormParser()
                parser.feed(get('/loans?copy_id=1&student_id=1')[1])
                values = dict(parser.forms[0]['hidden'], operator_id='1')
                receipt_url, body = post('/loans', values)
                self.assertIn('/requests/' + values['request_id'], receipt_url)
                self.assertIn('借出成功', body)
            finally:
                stop(process)
            process = start()
            try:
                self.assertIn('不可借', get('/copies?copy_code=007')[1])
                self.assertIn('模拟重启学生', get('/students?student_no=007')[1])
                self.assertIn('借出成功', get('/requests/' + values['request_id'])[1])
                self.assertEqual(post('/loans', values)[0], receipt_url)
            finally:
                stop(process)
