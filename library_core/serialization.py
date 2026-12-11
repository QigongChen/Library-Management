"""Strict JSON and shared request formats; never coerce business strings."""
import json
import math
import re
from collections.abc import Mapping
from uuid import UUID

from .errors import invalid

RESOURCE_KEY = re.compile(r'(COPY|STUDENT|LOAN):[1-9][0-9]*\Z', re.ASCII)
MAX_ID = 9223372036854775807


def _json_value(value):
    if value is None or type(value) in (bool, int):
        return
    if type(value) is float and math.isfinite(value):
        return
    if type(value) is str:
        value.encode('utf-8', errors='strict')
        return
    if type(value) is list:
        for item in value:
            _json_value(item)
        return
    if type(value) is dict and all(type(key) is str for key in value):
        for key, item in value.items():
            _json_value(key)
            _json_value(item)
        return
    raise ValueError('Only strict JSON values are accepted')


def dumps(value):
    try:
        _json_value(value)
        return json.dumps(value, ensure_ascii=False, allow_nan=False,
                          sort_keys=True, separators=(',', ':'))
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise invalid('必须提供有效的标准 JSON。') from None


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON key')
        result[key] = value
    return result


def loads_object(text):
    try:
        value = json.loads(text, object_pairs_hook=_unique_object,
                           parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
        dumps(value)
        if type(value) is not dict:
            raise ValueError('Object required')
        return value
    except (ValueError, TypeError, RecursionError):
        raise invalid('必须提供有效的 JSON 对象。') from None


def request_uuid(value):
    try:
        if type(value) is not str or str(UUID(value)) != value:
            raise ValueError()
    except (ValueError, AttributeError):
        raise invalid('请求号必须是标准 UUID。', field='request_id') from None
    return value


def versions_object(value):
    if isinstance(value, str):
        value = loads_object(value)
    if not isinstance(value, Mapping):
        raise invalid('版本必须为对象。', field='expected_versions')
    value = dict(value)
    for key, version in value.items():
        if (type(key) is not str or not RESOURCE_KEY.fullmatch(key)
                or len(key.split(':')[1]) > 19 or int(key.split(':')[1]) > MAX_ID
                or type(version) is not int or not 0 < version <= MAX_ID):
            raise invalid('资源版本格式无效。', field='expected_versions')
    return value
