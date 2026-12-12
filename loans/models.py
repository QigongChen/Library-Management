from django.db import models


class Loan(models.Model):
    class Status(models.TextChoices):
        ACTIVE = 'ACTIVE', '在借'
        RETURNED = 'RETURNED', '已归还'
        LOST = 'LOST', '遗失'
        VOIDED = 'VOIDED', '已撤销'

    copy = models.ForeignKey('catalog.BookCopy', on_delete=models.PROTECT)
    student = models.ForeignKey('students.Student', on_delete=models.PROTECT)
    borrowed_on = models.DateField()
    due_on = models.DateField()
    renew_count = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.ACTIVE)
    ended_at = models.DateTimeField(null=True, blank=True)
    return_condition = models.CharField(max_length=7, null=True, blank=True)
    damage_note = models.CharField(max_length=1000, null=True, blank=True)
    version = models.PositiveBigIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['copy'], condition=models.Q(status='ACTIVE'), name='loan_one_active_copy'),
            models.CheckConstraint(condition=models.Q(status__in=['ACTIVE', 'RETURNED', 'LOST', 'VOIDED']), name='loan_valid_status'),
            models.CheckConstraint(condition=models.Q(renew_count__in=[0, 1]), name='loan_renew_count'),
            models.CheckConstraint(condition=models.Q(version__gt=0), name='loan_positive_version'),
            models.CheckConstraint(condition=(models.Q(status='ACTIVE', ended_at__isnull=True) | models.Q(status__in=['RETURNED','LOST'], ended_at__isnull=False) | models.Q(status='VOIDED')), name='loan_ended_compatible'),
            models.CheckConstraint(condition=(~models.Q(status='RETURNED') | (models.Q(return_condition__isnull=False) & models.Q(return_condition__in=['GOOD','DAMAGED']))), name='loan_return_condition'),
            models.CheckConstraint(condition=(models.Q(return_condition__isnull=True) | models.Q(return_condition__in=['GOOD','DAMAGED'])), name='loan_valid_return_condition'),
            models.CheckConstraint(condition=(~models.Q(return_condition='DAMAGED') | (models.Q(damage_note__isnull=False) & ~models.Q(damage_note=''))), name='loan_damage_note'),
        ]
