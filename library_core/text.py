"""Single normalization rule for user-supplied business text, excluding credentials."""
import unicodedata

from .errors import invalid


def business_text(value, field):
    if type(value) is not str:
        raise invalid('请输入文本。', field=field)
    value = value.strip()
    if any(unicodedata.category(character) == 'Cc' for character in value):
        raise invalid('不能包含控制字符。', field=field)
    return value
