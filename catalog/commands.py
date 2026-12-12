from library_core.commands import Mutation
from library_core.errors import DomainError, invalid
from loans.references import effective_references
from .models import BookCopy
from .validation import registration

# The only fields a re-registration may correct; the business key never moves.
CORRECTABLE_FIELDS = ('title', 'author')


def _version_identifier(expected_versions, resource_type, message):
    """Re-registration addresses exactly one archived row of this type."""
    if len(expected_versions) != 1:
        raise invalid('重新登记必须且只能提供一个资源版本。', field='expected_versions')
    key, version = next(iter(expected_versions.items()))
    prefix, _, identifier = key.partition(':')
    if (prefix != resource_type or not identifier.isascii()
            or not identifier.isdecimal() or len(identifier) > 19):
        raise invalid(message, field='expected_versions')
    return int(identifier)


class RegisterCopy:
    def validate(self, payload):
        return registration(payload)

    def apply(self, prepared, expected_versions, identity):
        if expected_versions:
            return self._reregister(prepared, expected_versions)
        if prepared.pop('same_entity_ack', None):
            raise invalid('首次登记不接受同一对象声明。', field='same_entity_ack')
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

    def _reregister(self, prepared, expected_versions):
        """Re-activate the archived row of the same copy; never insert a second one."""
        copy_id = _version_identifier(expected_versions, 'COPY',
                                      '重新登记必须提供该实体册的 COPY 版本。')
        if not prepared.get('same_entity_ack'):
            raise invalid('重新登记必须先声明登记的是同一本书。', field='same_entity_ack')
        copy = BookCopy.objects.using('default').filter(pk=copy_id).first()
        if copy is None:
            raise DomainError('NOT_FOUND', '实体册不存在，无法重新登记。', status=404)
        if copy.copy_code != prepared['copy_code']:
            raise invalid('册号与要重新登记的实体册不一致。', field='copy_code')
        key = f'COPY:{copy.pk}'
        if expected_versions[key] != copy.version:
            raise DomainError('STALE_VERSION', '资料已变化，请刷新并重新确认。', status=409)
        if copy.is_effective:
            raise DomainError('INVALID_INPUT', '该实体册仍然有效，无需重新登记。', status=409)
        if effective_references(copy_id=copy.pk):
            raise DomainError('DEPENDENCY_EXISTS', '该实体册仍有未撤销的借阅记录（含已归还、遗失），请先逐笔撤销后再重新登记。',
                              status=409)
        before, after, changed = {}, {}, {}
        for field in CORRECTABLE_FIELDS:
            if getattr(copy, field) != prepared[field]:
                before[field] = getattr(copy, field)
                after[field] = prepared[field]
                changed[field] = prepared[field]
        before['is_effective'] = copy.is_effective
        after['is_effective'] = True
        for field, value in changed.items():
            setattr(copy, field, value)
        copy.is_effective = True
        copy.version += 1
        copy.save(using='default', update_fields=[*changed, 'is_effective', 'version'])
        return Mutation(before_fields={key: before}, after_fields={key: after},
                        resources=(('COPY', copy.pk),),
                        affected_ids={'copy_ids': [copy.pk], 'student_ids': [], 'loan_ids': []},
                        versions={key: copy.version}, message='实体册重新登记成功。')
