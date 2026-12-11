from django.db import models


class Student(models.Model):
    class_name = models.CharField(max_length=64)
    student_no = models.CharField(max_length=32)
    name = models.CharField(max_length=100)
    is_effective = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ['class_name', 'student_no', 'id']
        constraints = [
            models.UniqueConstraint(fields=['class_name', 'student_no'], name='unique_class_student_no'),
            models.CheckConstraint(condition=~models.Q(class_name='') & ~models.Q(student_no='') & ~models.Q(name=''),
                                   name='student_required_fields'),
            models.CheckConstraint(condition=models.Q(version__gte=1), name='student_positive_version'),
        ]
