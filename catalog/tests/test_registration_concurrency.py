"""AC-3.4.6: two independent connections re-register the same archived copy.

Mirrors ``catalog/tests/test_concurrency.py``: two real connections on the file
database, one barrier, and the product commands only.
"""
from datetime import date, datetime, time, timezone
import json
import threading
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import TransactionTestCase

from accounts.models import Operator
from accounts.operator_context import OperatorContext
from catalog.models import BookCopy
from library_core.commands import execute
from library_core.errors import DomainError
from library_core.models import Operation, OperationResource, RequestReceipt, UndoRecord


def instant(day):
    return datetime.combine(day, time(3), tzinfo=timezone.utc)


class RegistrationConcurrencyTests(TransactionTestCase):
    databases = {'default', 'read'}

    def setUp(self):
        self.assertTrue(Path(connections['default'].settings_dict['NAME']).is_file())
        self.account = get_user_model().objects.create_user('registration-concurrency')
        self.operator = Operator.objects.create(name='并发重登管理员', student_no='009')
        self.context = OperatorContext(self.account, self.operator.pk, str(uuid4()), {})
        registered = self.command('REGISTER_COPY',
                                  {'copy_code': '007', 'title': '旧书名', 'author': '旧作者'})
        copy = BookCopy.objects.get()
        self.command('UNDO', {'target_operation_id': registered['operation_id'], 'reason': '录错'},
                     {f'COPY:{copy.pk}': 1}, day=date(2026, 12, 2),
                     request_id=str(uuid4()))
        copy.refresh_from_db()
        self.assertEqual((copy.is_effective, copy.version), (False, 2))
        self.copy = copy
        self.versions = {f'COPY:{copy.pk}': 2}
        self.payload = {'copy_code': '007', 'title': '新书名', 'author': '新作者',
                        'same_entity_ack': True}

    def command(self, name, payload, versions=None, day=date(2026, 12, 1), request_id=None):
        context = OperatorContext(self.account, self.operator.pk, request_id or str(uuid4()),
                                  versions or {})
        with patch('library_core.commands.server_now', return_value=instant(day)):
            return execute(name, payload, context)

    def counts(self):
        return dict(zip(['copies', 'operations', 'resources', 'receipts', 'undos'], (
            model.objects.count() for model in (
                BookCopy, Operation, OperationResource, RequestReceipt, UndoRecord))))

    def race(self, same_request_id):
        barrier = threading.Barrier(2)
        responses, failures, connection_ids = [], [], []
        shared = str(uuid4())
        request_ids = [shared, shared if same_request_id else str(uuid4())]

        def submit(index):
            try:
                connections['default'].ensure_connection()
                connection_ids.append(id(connections['default'].connection))
                barrier.wait(5)
                try:
                    result = self.command('REGISTER_COPY', self.payload,
                                          self.versions, day=date(2026, 12, 3),
                                          request_id=request_ids[index])
                    responses.append({'request_id': request_ids[index], 'status': 303,
                                      'result': result})
                except DomainError as error:
                    responses.append({'request_id': request_ids[index], 'status': error.status,
                                      'error': error.as_dict()})
            except Exception as error:
                failures.append(error)
            finally:
                connections.close_all()

        threads = [threading.Thread(target=submit, args=(index,)) for index in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(15)
            self.assertFalse(thread.is_alive())
        self.assertFalse(failures)
        self.assertEqual(len(set(connection_ids)), 2)
        return responses

    def test_same_archived_version_different_request_ids_reactivates_exactly_once(self):
        responses = self.race(False)
        self.assertEqual([response['status'] for response in responses].count(303), 1, responses)
        loser = next(response for response in responses if 'error' in response)
        self.assertIn(loser['error']['code'], ('STALE_VERSION', 'BUSY'))
        self.copy.refresh_from_db()
        self.assertEqual((self.copy.is_effective, self.copy.version, self.copy.title,
                          self.copy.author), (True, 3, '新书名', '新作者'))
        self.assertEqual(BookCopy.objects.count(), 1)
        self.assertEqual(BookCopy.objects.filter(is_effective=True).count(), 1)
        self.assertEqual(Operation.objects.filter(kind='REGISTER_COPY').count(), 2)
        self.assertEqual(Operation.objects.filter(kind='UNDO').count(), 1)
        self.assertEqual(UndoRecord.objects.count(), 1)
        self.assertEqual(self.counts(),
                         dict(copies=1, operations=3, resources=3, receipts=3, undos=1))

        # The winning request id returns its original receipt, not a new write.
        winner = next(response for response in responses if 'result' in response)
        replay = self.command('REGISTER_COPY', self.payload, self.versions,
                              day=date(2026, 12, 9), request_id=winner['request_id'])
        self.assertEqual(replay, winner['result'])
        self.assertEqual(self.counts(),
                         dict(copies=1, operations=3, resources=3, receipts=3, undos=1))
        print('REGISTRATION_CONCURRENCY ' + json.dumps({
            'same_request_id': False, 'clock': instant(date(2026, 12, 3)).isoformat(),
            'input': self.payload, 'expected_versions': self.versions,
            'responses': responses, 'final_counts': self.counts(),
            'copy_version': self.copy.version, 'independent_connections': 2},
            ensure_ascii=False))

    def test_same_request_id_returns_one_receipt_and_one_effective_row(self):
        responses = self.race(True)
        self.assertEqual([response['status'] for response in responses], [303, 303], responses)
        self.assertEqual(responses[0]['result'], responses[1]['result'])
        self.copy.refresh_from_db()
        self.assertEqual((self.copy.is_effective, self.copy.version), (True, 3))
        self.assertEqual(BookCopy.objects.count(), 1)
        self.assertEqual(Operation.objects.filter(kind='REGISTER_COPY').count(), 2)
        self.assertEqual(self.counts(),
                         dict(copies=1, operations=3, resources=3, receipts=3, undos=1))
        print('REGISTRATION_CONCURRENCY ' + json.dumps({
            'same_request_id': True, 'clock': instant(date(2026, 12, 3)).isoformat(),
            'input': self.payload, 'expected_versions': self.versions,
            'responses': responses,
            'final_counts': self.counts(), 'copy_version': 3,
            'independent_connections': 2}, ensure_ascii=False))
