"""Read-only lookup of one archived registration, keyed by its business key.

Archived rows are invisible in the ordinary listing queries; this is the only
protected read that returns them, so a correction can address the original row
instead of inventing a second one under the same business key.
"""
from library_core.errors import invalid
from loans.references import effective_references
from students.models import Student
from students.policies import text_field as student_text_field
from .models import BookCopy
from .validation import text_field as copy_text_field


def _result(instant, resource_type, identifier, record, is_effective, versions, referenced):
    return {'as_of': instant.isoformat(), 'resource_type': resource_type,
            'existing_id': identifier, 'existing_record': record,
            'is_effective': is_effective, 'versions': versions,
            'can_reregister': bool(record) and not is_effective and not referenced}


def registration_preview(filters, account, instant, today):
    resource_type = filters.get('resource_type')
    if resource_type == 'COPY':
        if set(filters) != {'resource_type', 'copy_code'}:
            raise invalid('册号预览仅接受 resource_type 与 copy_code。')
        copy = BookCopy.objects.using('read').filter(
            copy_code=copy_text_field(filters['copy_code'], 'copy_code')).first()
        if copy is None:
            return _result(instant, 'COPY', None, None, None, {}, False)
        record = dict(copy_id=copy.pk, copy_code=copy.copy_code, title=copy.title, author=copy.author)
        return _result(instant, 'COPY', copy.pk, record, copy.is_effective,
                       {f'COPY:{copy.pk}': copy.version},
                       effective_references(copy_id=copy.pk, alias='read'))
    if resource_type == 'STUDENT':
        if set(filters) != {'resource_type', 'class_name', 'student_no'}:
            raise invalid('学生预览仅接受 resource_type、班级和学号。')
        student = Student.objects.using('read').filter(
            class_name=student_text_field(filters['class_name'], 'class_name', required=True),
            student_no=student_text_field(filters['student_no'], 'student_no', required=True)).first()
        if student is None:
            return _result(instant, 'STUDENT', None, None, None, {}, False)
        record = dict(student_id=student.pk, class_name=student.class_name,
                      student_no=student.student_no, name=student.name)
        return _result(instant, 'STUDENT', student.pk, record, student.is_effective,
                       {f'STUDENT:{student.pk}': student.version},
                       effective_references(student_id=student.pk, alias='read'))
    raise invalid('请选择按册号（COPY）或按班级和学号（STUDENT）预览。')
