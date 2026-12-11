"""The read alias is the same file, with a separate DEFERRED connection."""
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.db import connections
from django.db.backends.signals import connection_created
from django.dispatch import receiver


@receiver(connection_created, dispatch_uid='library_core.read_only')
def configure_read_connection(sender, connection, **kwargs):
    if connection.alias != 'read':
        return
    primary = connections['default'].settings_dict
    if (Path(connection.settings_dict['NAME']).resolve() != Path(primary['NAME']).resolve()
            or connection.settings_dict['OPTIONS'].get('transaction_mode') != 'DEFERRED'):
        raise ImproperlyConfigured('read 必须以 DEFERRED 连接 default 的同一文件。')
    with connection.cursor() as cursor:
        cursor.execute('PRAGMA query_only = ON')
