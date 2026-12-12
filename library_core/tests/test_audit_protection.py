"""Database enforcement must apply to independent connections and raw SQL."""
import sqlite3
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import TransactionTestCase

from accounts.models import Operator
from accounts.operator_context import OperatorContext
from library_core.commands import execute
from library_core.errors import DomainError
from library_core.models import Operation, OperationResource, RequestReceipt, UndoRecord


class AuditDatabaseProtectionTests(TransactionTestCase):
    databases = {'default', 'read'}

    def setUp(self):
        self.account = get_user_model().objects.create_user('audit-protection')
        self.operator = Operator.objects.create(name='模拟经办', student_no='007')
        self.context = OperatorContext(self.account, self.operator.pk, str(uuid4()), {})
        self.payload = {'copy_code': '保护-007', 'title': '保护测试', 'author': '模拟'}
        self.result = execute('REGISTER_COPY', self.payload, self.context)
        original = Operation.objects.get(pk=self.result['operation_id'])
        undo = Operation.objects.create(
            kind='UNDO', account=self.account, operator=self.operator,
            operator_name=self.operator.name, operator_student_no=self.operator.student_no,
            occurred_at=original.occurred_at, input='{}', before_fields='{}', after_fields='{}')
        UndoRecord.objects.create(target_operation=original, undo_operation=undo, reason='测试',
            account=self.account, operator=self.operator, operator_name=self.operator.name,
            operator_student_no=self.operator.student_no, occurred_at=original.occurred_at)

    def test_independent_connection_cannot_update_delete_or_replace_audit_rows(self):
        database = sqlite3.connect(connections['default'].settings_dict['NAME'])
        self.addCleanup(database.close)
        for model in (Operation, OperationResource, RequestReceipt, UndoRecord):
            table = model._meta.db_table
            original = database.execute(f'SELECT * FROM {table} ORDER BY id').fetchall()
            columns = [row[1] for row in database.execute(f'PRAGMA table_info({table})')]
            names = ', '.join(columns)
            # Disable recursive delete triggers to ensure REPLACE is blocked by
            # the conflict-aware INSERT guard itself, including non-PK keys.
            database.execute('PRAGMA recursive_triggers = OFF')
            statements = [
                f'UPDATE {table} SET id = id',
                f'DELETE FROM {table}',
                f'INSERT OR REPLACE INTO {table} SELECT * FROM {table}',
            ]
            if model is not Operation:
                replacement = ', '.join('id + 10000' if name == 'id' else name for name in columns)
                statements.append(f'INSERT OR REPLACE INTO {table} ({names}) SELECT {replacement} FROM {table}')
            for statement in statements:
                with self.subTest(table=table, statement=statement):
                    with self.assertRaisesRegex(sqlite3.IntegrityError, 'append-only'):
                        database.execute(statement)
                    database.rollback()
                    self.assertEqual(database.execute(f'SELECT * FROM {table} ORDER BY id').fetchall(), original)

    def test_normal_append_and_receipt_replay_still_work(self):
        self.assertEqual(execute('REGISTER_COPY', self.payload, self.context), self.result)
        next_context = OperatorContext(self.account, self.operator.pk, str(uuid4()), {})
        result = execute('REGISTER_COPY', dict(self.payload, copy_code='保护-008'), next_context)
        self.assertNotEqual(result['operation_id'], self.result['operation_id'])
        self.assertEqual(RequestReceipt.objects.count(), 2)

    def test_stricter_text_rules_preserve_successful_historical_receipt_replay(self):
        payload = dict(self.payload, copy_code='旧规则', title='旧\x01书名')
        context = OperatorContext(self.account, self.operator.pk, str(uuid4()), {})
        with patch('catalog.validation.business_text', side_effect=lambda value, field: value.strip()):
            result = execute('REGISTER_COPY', payload, context)
        self.assertEqual(execute('REGISTER_COPY', payload, context), result)
        new_context = OperatorContext(self.account, self.operator.pk, str(uuid4()), {})
        with self.assertRaises(DomainError) as error:
            execute('REGISTER_COPY', dict(payload, copy_code='新规则'), new_context)
        self.assertEqual(error.exception.code, 'INVALID_INPUT')
        self.assertEqual(RequestReceipt.objects.count(), 2)
