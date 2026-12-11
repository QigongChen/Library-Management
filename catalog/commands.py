from library_core.commands import Mutation
from library_core.errors import DomainError, invalid
from .models import BookCopy
from .validation import registration


class RegisterCopy:
    def validate(self, payload):
        return registration(payload)

    def apply(self, prepared, expected_versions, identity):
        if expected_versions:
            raise invalid('新登记的资源版本必须为空对象。', field='expected_versions')
        # The outer IMMEDIATE transaction serializes this check and insert.
        # Unrelated database integrity failures remain INTERNAL_ERROR in core.
        if BookCopy.objects.using('default').filter(copy_code=prepared['copy_code']).exists():
            message = '该册号已登记，请使用独立的册号。'
            raise DomainError('INVALID_INPUT', message, status=409,
                              field_errors={'copy_code': [message]})
        copy = BookCopy.objects.using('default').create(**prepared)
        fields = dict(prepared, condition=str(copy.condition), is_effective=copy.is_effective)
        return Mutation(after_fields={f'COPY:{copy.pk}': fields}, resources=(('COPY', copy.pk),),
                        affected_ids={'copy_ids': [copy.pk], 'student_ids': [], 'loan_ids': []},
                        versions={f'COPY:{copy.pk}': copy.version}, message='实体册登记成功。')
