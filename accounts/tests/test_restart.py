"""HTTP clients against genuinely stopped/restarted processes and a temporary file DB."""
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
from unittest import TestCase

from django.conf import settings


class RestartPersistenceTests(TestCase):
    def test_file_database_session_survives_restart_but_logged_out_cookie_does_not(self):
        with tempfile.TemporaryDirectory(prefix='library-auth-') as directory:
            env = dict(os.environ, LIBRARY_DATABASE_PATH=str(Path(directory) / 'test.sqlite3'),
                       PYTHONIOENCODING='utf-8')
            base = [sys.executable, str(settings.BASE_DIR / 'manage.py')]
            subprocess.run(base + ['migrate', '--noinput'], env=env, cwd=settings.BASE_DIR,
                           check=True, capture_output=True, timeout=60)
            # Exercise the actual interactive command using simulated terminal input.
            script = (
                "import os; os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings'); "
                "import django; django.setup(); from unittest.mock import patch; "
                "from django.core.management import call_command; "
                "p=patch('builtins.input',return_value='restart'); p.start(); "
                "q=patch('accounts.management.commands.init_account.getpass',"
                "return_value='Restart-test!57-safe'); q.start(); call_command('init_account')"
            )
            subprocess.run([sys.executable, '-c', script], env=env, cwd=settings.BASE_DIR,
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

            def post(path, values):
                token = next(cookie.value for cookie in jar if cookie.name == 'csrftoken')
                data = urllib.parse.urlencode(dict(values, csrfmiddlewaretoken=token)).encode()
                with opener.open(origin + path, data, timeout=3) as response:
                    return response.url, response.read().decode('utf-8')

            def start():
                log = tempfile.TemporaryFile(mode='w+b')
                process = subprocess.Popen(base + ['runserver', f'127.0.0.1:{port}', '--noreload'],
                                           env=env, cwd=settings.BASE_DIR, stdout=log, stderr=log)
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
                            self.fail('测试服务器启动失败: ' + details)
                        time.sleep(.1)
                process.terminate()
                process.wait(timeout=10)
                log.close()
                self.fail('测试服务器未就绪')

            def stop(process):
                process.terminate()
                process.wait(timeout=10)
                process.test_log.close()

            process = start()
            try:
                url, body = post('/login', {'username': 'restart',
                                           'password': 'Restart-test!57-safe'})
                self.assertEqual(url, origin + '/')
                self.assertIn('已登录', body)
                old_cookie = next(cookie for cookie in jar if cookie.name == 'sessionid')
            finally:
                stop(process)
            process = start()
            try:
                self.assertIn('当前共用账号', get('/')[1])
                self.assertIn('实体册登记与查询', get('/copies')[1])
                self.assertIn('学生登记与查询', get('/students')[1])
                post('/logout', {})
            finally:
                stop(process)
            # Replay the exact pre-logout cookie after another full restart.
            jar.set_cookie(old_cookie)
            process = start()
            try:
                url, body = get('/')
                self.assertIn('/login?next=/', url)
                self.assertNotIn('当前共用账号', body)
                for path in ('/copies', '/students'):
                    self.assertIn('/login?next=' + path, get(path)[0])
            finally:
                stop(process)
