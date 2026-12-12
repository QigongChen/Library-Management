from django.db import IntegrityError, transaction
from django.test import TransactionTestCase
from .test_queries import HistoryFixture
from library_core.models import UndoRecord

class UndoTests(HistoryFixture, TransactionTestCase):
    def test_append_only_and_unique(self):
        target=self.operation()
        undo=self.operation('UNDO')
        fields=dict(target_operation=target,undo_operation=undo,reason='错误',account=self.account,operator=self.operator,operator_name='管理员',operator_student_no='009',occurred_at=undo.occurred_at)
        record=UndoRecord.objects.create(**fields)
        with self.assertRaises(TypeError): record.save()
        with self.assertRaises(TypeError): record.delete()
        with self.assertRaises(TypeError): UndoRecord.objects.all().update(reason='改写')
        with self.assertRaises(IntegrityError), transaction.atomic(): UndoRecord.objects.create(**fields)
