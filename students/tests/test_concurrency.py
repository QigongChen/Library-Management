from dataclasses import replace
from datetime import datetime, timezone
import json
import sqlite3
import threading
import time
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import TransactionTestCase

from accounts.models import Operator
from accounts.operator_context import OperatorContext
from students.models import Student
from library_core.commands import execute
from library_core.errors import DomainError
from library_core.models import Operation, OperationResource, RequestReceipt
from library_core.queries import query


class StudentConcurrencyTests(TransactionTestCase):
    databases = {'default', 'read'}

    def setUp(self):
        self.account = get_user_model().objects.create_user('concurrency-shared')
        self.operator = Operator.objects.create(name='并发模拟管理员', student_no='007')
        self.context = OperatorContext(self.account, self.operator.pk, str(uuid4()), {})
        self.payload = {'class_name': '007', 'student_no': '并发模拟书', 'name': '模拟作者'}

    def counts(self):
        return dict(zip(['students', 'operations', 'resources', 'receipts'], (
            model.objects.count() for model in (Student, Operation, OperationResource, RequestReceipt))))

    def race(self, same_uuid):
        barrier = threading.Barrier(2)
        responses, failures, connection_ids = [], [], []
        request_ids = [self.context.request_id, self.context.request_id if same_uuid else str(uuid4())]
        instant = datetime(2026, 12, 11, 14, 0, tzinfo=timezone.utc)
        def submit(index):
            try:
                connections['default'].ensure_connection()
                connection_ids.append(id(connections['default'].connection))
                barrier.wait(5)
                try:
                    result = execute('REGISTER_STUDENT', self.payload, replace(self.context, request_id=request_ids[index]))
                    responses.append({'request_id': request_ids[index], 'status': 303, 'result': result})
                except DomainError as error:
                    responses.append({'request_id': request_ids[index], 'status': error.status, 'error': error.as_dict()})
            except Exception as error:
                failures.append(error)
            finally:
                connections.close_all()
        with patch('library_core.commands.server_now', return_value=instant):
            threads = [threading.Thread(target=submit, args=(index,)) for index in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(12)
                self.assertFalse(thread.is_alive())
        self.assertFalse(failures)
        self.assertEqual(len(set(connection_ids)), 2)
        self.assertEqual(self.counts(), dict.fromkeys(['students', 'operations', 'resources', 'receipts'], 1))
        self.assertEqual(Student.objects.get().version, 1)
        self.assertEqual(Operation.objects.get().occurred_at, instant)
        print('STUDENT_CONCURRENCY ' + json.dumps({'same_uuid': same_uuid,
            'clock': instant.isoformat(), 'input': self.payload, 'responses': responses,
            'final_counts': self.counts(), 'student_version': 1, 'independent_connections': 2}, ensure_ascii=False))
        return responses

    def test_different_uuids_same_student_exactly_one_success(self):
        responses = self.race(False)
        self.assertEqual(sorted(response['status'] for response in responses), [303, 409])
        self.assertEqual([response['error']['code'] for response in responses if 'error' in response], ['INVALID_INPUT'])

    def test_same_uuid_same_content_returns_one_receipt(self):
        responses = self.race(True)
        self.assertEqual(responses[0]['result'], responses[1]['result'])

    def test_five_second_lock_timeout_returns_busy_then_original_id_succeeds(self):
        holder = sqlite3.connect(connections['default'].settings_dict['NAME'], timeout=0)
        try:
            holder.execute('BEGIN IMMEDIATE')
            start = time.monotonic()
            with self.assertRaises(DomainError) as error:
                execute('REGISTER_STUDENT', self.payload, self.context)
            elapsed = time.monotonic() - start
            self.assertEqual((error.exception.code, error.exception.status, error.exception.retryable), ('BUSY', 503, True))
            self.assertGreaterEqual(elapsed, 4.5)
            self.assertLess(elapsed, 8)
            self.assertEqual(self.counts(), dict.fromkeys(['students', 'operations', 'resources', 'receipts'], 0))
            print('STUDENT_BUSY ' + json.dumps({'request_id': self.context.request_id,
                'elapsed_seconds': round(elapsed, 3), 'error': error.exception.as_dict(), 'final_counts': self.counts()}, ensure_ascii=False))
        finally:
            holder.rollback()
            holder.close()
        execute('REGISTER_STUDENT', self.payload, self.context)
        self.assertEqual(self.counts(), dict.fromkeys(['students', 'operations', 'resources', 'receipts'], 1))

    def test_students_count_and_items_are_one_snapshot_during_concurrent_insert(self):
        from django.db.models.query import QuerySet
        original = QuerySet.count
        ready = threading.Event()
        finished = threading.Event()
        failures, threads = [], []
        database_path = connections['default'].settings_dict['NAME']
        def writer():
            connection = sqlite3.connect(database_path, timeout=5)
            try:
                connection.execute('BEGIN IMMEDIATE')
                connection.execute("INSERT INTO students_student(class_name,student_no,name,is_effective,version) VALUES ('later','008','模拟学生',1,1)")
                ready.set()
                connection.commit()
            except Exception as error:
                failures.append(error)
            finally:
                connection.close()
                finished.set()
        def counted(records):
            count = original(records)
            if records.model is Student and records.db == 'read':
                thread = threading.Thread(target=writer)
                threads.append(thread)
                thread.start()
                self.assertTrue(ready.wait(3))
                self.assertFalse(finished.is_set())
            return count
        with patch.object(QuerySet, 'count', counted):
            result = query('students', {}, self.account)
        for thread in threads:
            thread.join(6)
            self.assertFalse(thread.is_alive())
        self.assertFalse(failures)
        self.assertEqual((result['total'], result['items']), (0, []))
        self.assertEqual(Student.objects.count(), 1)
        with self.assertNumQueries(0, using='read'):
            self.assertEqual(json.loads(json.dumps(result))['total'], 0)

    def test_commit_busy_after_receipt_insert_rolls_back_all_and_retries_same_uuid(self):
        reader = sqlite3.connect(connections['default'].settings_dict['NAME'], timeout=0)
        inserted = []
        original_save = RequestReceipt.save
        def observed_save(receipt, *args, **kwargs):
            result = original_save(receipt, *args, **kwargs)
            inserted.append(self.counts())
            return result
        try:
            reader.execute('BEGIN DEFERRED')
            reader.execute('SELECT count(*) FROM students_student').fetchone()
            with patch.object(RequestReceipt, 'save', observed_save):
                start = time.monotonic()
                with self.assertRaises(DomainError) as error:
                    execute('REGISTER_STUDENT', self.payload, self.context)
            elapsed = time.monotonic() - start
            self.assertEqual(inserted, [dict.fromkeys(['students', 'operations', 'resources', 'receipts'], 1)])
            self.assertEqual((error.exception.code, error.exception.status), ('BUSY', 503))
            self.assertGreaterEqual(elapsed, 4.5)
            self.assertEqual(self.counts(), dict.fromkeys(['students', 'operations', 'resources', 'receipts'], 0))
            print('STUDENT_COMMIT_BUSY ' + json.dumps({'request_id': self.context.request_id,
                'before_commit_counts': inserted[0], 'elapsed_seconds': round(elapsed, 3),
                'error': error.exception.as_dict(), 'after_rollback_counts': self.counts()}, ensure_ascii=False))
        finally:
            reader.rollback()
            reader.close()
        result = execute('REGISTER_STUDENT', self.payload, self.context)
        self.assertEqual(result['request_id'], self.context.request_id)
        self.assertEqual(self.counts(), dict.fromkeys(['students', 'operations', 'resources', 'receipts'], 1))
