"""Local-only demonstration settings, based on Django startproject."""
import os
import secrets
import sqlite3
import tempfile
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
LOCAL_DIR = BASE_DIR / '.local'
LOCAL_DIR.mkdir(exist_ok=True)
SECRET_PATH = LOCAL_DIR / 'secret_key'
try:
    with SECRET_PATH.open('x', encoding='utf-8') as secret_file:
        secret_file.write(secrets.token_urlsafe(64))
except FileExistsError:
    pass
SECRET_KEY = SECRET_PATH.read_text(encoding='utf-8').strip()
if len(SECRET_KEY) < 50:
    raise ImproperlyConfigured('本地密钥文件无效，请恢复原密钥。')
if sqlite3.sqlite_version_info < (3, 31, 0):
    raise ImproperlyConfigured('SQLite 必须至少为 3.31.0。')
DEBUG = False
ALLOWED_HOSTS = ['127.0.0.1', 'localhost', '[::1]']
INSTALLED_APPS = [
    'django.contrib.auth', 'django.contrib.contenttypes',
    'django.contrib.sessions', 'django.contrib.messages',
    'django.contrib.staticfiles', 'accounts.apps.AccountsConfig',
    'library_core.apps.LibraryCoreConfig',
    'catalog.apps.CatalogConfig',
    'students.apps.StudentsConfig',
    'loans.apps.LoansConfig',
    'history.apps.HistoryConfig',
    'reports.apps.ReportsConfig',
]
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]
ROOT_URLCONF = 'config.urls'
TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'DIRS': [BASE_DIR / 'templates'], 'APP_DIRS': True,
    'OPTIONS': {'context_processors': [
        'django.template.context_processors.request',
        'django.contrib.auth.context_processors.auth',
        'django.contrib.messages.context_processors.messages',
    ]},
}]
WSGI_APPLICATION = 'config.wsgi.application'
# Override is for isolated process tests, never their demonstration database.
DATABASES = {'default': {
    'ENGINE': 'django.db.backends.sqlite3',
    'NAME': Path(os.environ.get('LIBRARY_DATABASE_PATH', LOCAL_DIR / 'db.sqlite3')).resolve(),
    'OPTIONS': {'timeout': 5, 'transaction_mode': 'IMMEDIATE'},
    'ATOMIC_REQUESTS': False,
    'TEST': {'NAME': Path(tempfile.gettempdir()) / f'library-tests-{os.getpid()}.sqlite3'},
}}
DATABASES['read'] = {
    'ENGINE': 'django.db.backends.sqlite3',
    'NAME': DATABASES['default']['NAME'],
    'OPTIONS': {'timeout': 5, 'transaction_mode': 'DEFERRED'},
    'ATOMIC_REQUESTS': False,
    'TEST': {'MIRROR': 'default'},
}
DATABASE_ROUTERS = ['library_core.routers.MigrationRouter']
TEST_RUNNER = 'library_core.test_runner.AuditTestRunner'
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]
LANGUAGE_CODE = 'zh-hans'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
LOGIN_URL = '/login'
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = '/login'
SESSION_ENGINE = 'django.contrib.sessions.backends.db'
SESSION_COOKIE_AGE = 8 * 60 * 60
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'
# Loopback HTTP demonstration; HTTPS deployment needs separate settings.
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
