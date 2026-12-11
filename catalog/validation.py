"""One field boundary shared by the form and directly invoked policy/query."""
from library_core.errors import DomainError, invalid

FIELDS = {'copy_code': (64, '册号'), 'title': (200, '书名'), 'author': (100, '作者')}


def text_field(value, field, *, optional=False):
    maximum, label = FIELDS[field]
    if type(value) is not str:
        raise invalid(f'{label}必须为文本。', field=field)
    value = value.strip()
    if (not optional and not value) or len(value) > maximum:
        raise invalid(f'{label}不能为空且最多{maximum}个字符。', field=field)
    return value


def registration(payload):
    if set(payload) != set(FIELDS):
        raise invalid('登记仅接受册号、书名和作者。')
    result, errors = {}, {}
    for field in FIELDS:
        try:
            result[field] = text_field(payload[field], field)
        except DomainError as error:
            errors.update(error.field_errors)
    if errors:
        raise DomainError('INVALID_INPUT', '请检查登记资料。', field_errors=errors)
    return result


def positive_page(value, field):
    if type(value) is str and value.isascii() and value.isdecimal() and len(value) <= 10:
        value = int(value)
    if type(value) is not int or not 0 < value <= 2147483647:
        raise invalid('页码和每页条数必须是正整数。', field=field)
    return value
