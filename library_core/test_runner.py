"""Allow Django's test-only flush to clean databases protected by audit triggers."""
from importlib import import_module
from unittest.mock import patch

from django.db import connections
from django.test.runner import DiscoverRunner


class AuditTestRunner(DiscoverRunner):
    def run_suite(self, suite, **kwargs):
        protection = import_module('library_core.migrations.0003_protect_audit_records')
        operations = connections['default'].ops
        sql_flush = operations.sql_flush

        def cleanup_sql(*args, **options):
            statements = sql_flush(*args, **options)
            if not statements:
                return statements
            # This runs only inside manage.py test. The triggers are restored
            # within flush's transaction, before the next test can execute.
            return [*protection.DROP_SQL, *statements, *protection.CREATE_SQL]

        with patch.object(operations, 'sql_flush', side_effect=cleanup_sql):
            return super().run_suite(suite, **kwargs)
