from django.db import models


class BookCopy(models.Model):
    class Condition(models.TextChoices):
        GOOD = 'GOOD', '完好'
        DAMAGED = 'DAMAGED', '破损'
        LOST = 'LOST', '遗失'

    copy_code = models.CharField(max_length=64, unique=True)
    title = models.CharField(max_length=200)
    author = models.CharField(max_length=100)
    condition = models.CharField(max_length=7, choices=Condition.choices, default=Condition.GOOD)
    is_effective = models.BooleanField(default=True)
    version = models.PositiveBigIntegerField(default=1)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(condition__in=['GOOD', 'DAMAGED', 'LOST']),
                                   name='copy_valid_condition'),
            models.CheckConstraint(condition=models.Q(version__gt=0), name='copy_positive_version'),
        ]
