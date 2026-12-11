from django.db import models

class Operator(models.Model):
    """An explicitly declared person, independent of the shared login account."""

    name = models.CharField(max_length=100)
    student_no = models.CharField(max_length=32, unique=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f'{self.name}（{self.student_no}）'
