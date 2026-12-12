"""Protect audit rows even when callers bypass the ORM."""
from django.db import migrations


# Frozen SQL shared with the test runner's explicit database cleanup boundary.
CONFLICTS = {
    'operation': 'id = NEW.id',
    'operationresource': '(id = NEW.id) OR (operation_id = NEW.operation_id AND '
                         'resource_type = NEW.resource_type AND resource_id = NEW.resource_id)',
    'requestreceipt': '(id = NEW.id) OR (operation_id = NEW.operation_id) OR '
                      '(account_id = NEW.account_id AND request_id = NEW.request_id)',
    'undorecord': '(id = NEW.id) OR (target_operation_id = NEW.target_operation_id) OR '
                  '(undo_operation_id = NEW.undo_operation_id)',
}
CREATE_SQL = []
DROP_SQL = []
for model, conflict in CONFLICTS.items():
    table = f'library_core_{model}'
    for event in ('UPDATE', 'DELETE', 'INSERT'):
        trigger = f'{table}_append_only_{event.lower()}'
        condition = f' WHEN EXISTS (SELECT 1 FROM {table} WHERE {conflict})' if event == 'INSERT' else ''
        CREATE_SQL.append(
            f'CREATE TRIGGER {trigger} BEFORE {event} ON {table}{condition} '
            "BEGIN SELECT RAISE(ABORT, 'Audit records are append-only'); END;"
        )
        DROP_SQL.append(f'DROP TRIGGER IF EXISTS {trigger};')


class Migration(migrations.Migration):
    dependencies = [('library_core', '0002_undorecord')]
    operations = [migrations.RunSQL(CREATE_SQL, reverse_sql=DROP_SQL)]
