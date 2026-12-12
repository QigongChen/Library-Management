from django.conf import settings
from django.db import models


class AppendOnlyQuerySet(models.QuerySet):
    def bulk_create(self, objs, batch_size=None, ignore_conflicts=False,
                    update_conflicts=False, update_fields=None, unique_fields=None):
        if update_conflicts:
            raise TypeError('审计记录只允许追加。')
        return super().bulk_create(objs, batch_size=batch_size, ignore_conflicts=ignore_conflicts,
                                   update_conflicts=update_conflicts, update_fields=update_fields,
                                   unique_fields=unique_fields)

    def update(self, **kwargs):
        raise TypeError('审计记录只允许追加。')

    def delete(self):
        raise TypeError('审计记录不可删除。')

    def bulk_update(self, *args, **kwargs):
        raise TypeError('审计记录只允许追加。')


class AppendOnlyModel(models.Model):
    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise TypeError('审计记录只允许追加。')
        # A newly constructed object with an existing explicit PK must never
        # take Django's usual UPDATE-before-INSERT path.
        kwargs['force_insert'] = True
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise TypeError('审计记录不可删除。')


class Operation(AppendOnlyModel):
    class Kind(models.TextChoices):
        REGISTER_COPY = 'REGISTER_COPY'
        REGISTER_STUDENT = 'REGISTER_STUDENT'
        BORROW = 'BORROW'
        RENEW = 'RENEW'
        RETURN = 'RETURN'
        MARK_LOST = 'MARK_LOST'
        REPAIR = 'REPAIR'
        UNDO = 'UNDO'

    kind = models.CharField(max_length=20, choices=Kind.choices)
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    operator = models.ForeignKey('accounts.Operator', on_delete=models.PROTECT)
    operator_name = models.CharField(max_length=100)
    operator_student_no = models.CharField(max_length=32)
    occurred_at = models.DateTimeField()
    input = models.TextField()
    before_fields = models.TextField()
    after_fields = models.TextField()
    schema_version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(kind__in=[
            'REGISTER_COPY', 'REGISTER_STUDENT', 'BORROW', 'RENEW', 'RETURN',
            'MARK_LOST', 'REPAIR', 'UNDO']), name='operation_valid_kind'),
            models.CheckConstraint(condition=models.Q(schema_version__gte=1),
                                   name='operation_positive_schema')]


class OperationResource(AppendOnlyModel):
    class ResourceType(models.TextChoices):
        COPY = 'COPY'
        STUDENT = 'STUDENT'

    operation = models.ForeignKey(Operation, on_delete=models.PROTECT, related_name='resources')
    resource_type = models.CharField(max_length=7, choices=ResourceType.choices)
    resource_id = models.PositiveBigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['operation', 'resource_type', 'resource_id'],
                                    name='unique_operation_resource'),
            models.CheckConstraint(condition=models.Q(resource_id__gt=0), name='positive_resource_id'),
            models.CheckConstraint(condition=models.Q(resource_type__in=['COPY', 'STUDENT']),
                                   name='valid_resource_type'),
        ]


class RequestReceipt(AppendOnlyModel):
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    request_id = models.UUIDField()
    payload_hash = models.CharField(max_length=64)
    operation = models.OneToOneField(Operation, on_delete=models.PROTECT)
    result_json = models.TextField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['account', 'request_id'],
                                               name='unique_account_request')]


class UndoRecord(AppendOnlyModel):
    target_operation = models.OneToOneField(Operation, on_delete=models.PROTECT, related_name='undo_record')
    undo_operation = models.OneToOneField(Operation, on_delete=models.PROTECT, related_name='undo_target')
    reason = models.CharField(max_length=1000)
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    operator = models.ForeignKey('accounts.Operator', on_delete=models.PROTECT)
    operator_name = models.CharField(max_length=100)
    operator_student_no = models.CharField(max_length=32)
    occurred_at = models.DateTimeField()
