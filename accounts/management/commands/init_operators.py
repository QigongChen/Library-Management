import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import Operator
from library_core.errors import DomainError
from library_core.text import business_text


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('JSON 对象含重复字段。')
        result[key] = value
    return result


def load_candidates(path):
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8-sig'), object_pairs_hook=unique_keys)
    except (OSError, UnicodeError, ValueError) as exc:
        raise CommandError(f'无法读取 UTF-8 JSON 配置：{exc}') from None
    if not isinstance(data, list) or not 1 <= len(data) <= 2:
        raise CommandError('配置必须是含 1～2 人的 JSON 数组。')
    candidates = []
    seen = set()
    for entry in data:
        if not isinstance(entry, dict) or set(entry) != {'name', 'student_no'}:
            raise CommandError('每人必须且只能含 name 和 student_no。')
        normalized = {}
        for key, limit in [('name', 100), ('student_no', 32)]:
            value = entry[key]
            if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
                raise CommandError(f'{key} 必须是非空字符串，最多 {limit} 字符。')
            try:
                normalized[key] = business_text(value, key)
            except DomainError as error:
                raise CommandError(error.message) from None
            try:
                normalized[key].encode('utf-8')
            except UnicodeEncodeError:
                raise CommandError(f'{key} 必须是有效的 UTF-8 文本。') from None
        if normalized['student_no'] in seen:
            raise CommandError('配置含重复学号。')
        seen.add(normalized['student_no'])
        candidates.append(normalized)
    return candidates


class Command(BaseCommand):
    help = '由 UTF-8 JSON 初始化 1～2 名实际管理员候选；重试不覆盖旧资料。'

    def add_arguments(self, parser):
        parser.add_argument('--config', required=True, help='UTF-8 JSON 数组文件路径')

    def handle(self, *args, **options):
        candidates = load_candidates(options['config'])
        # default uses IMMEDIATE: acquire the write lock before reading existing rows.
        with transaction.atomic(using='default'):
            existing = {person.student_no: person for person in Operator.objects.using('default').all()}
            additions = []
            for candidate in candidates:
                old = existing.get(candidate['student_no'])
                if old is not None:
                    if old.name != candidate['name']:
                        raise CommandError('学号对应的旧姓名冲突，未写入任何候选。')
                else:
                    additions.append(Operator(**candidate))
            if len(existing) + len(additions) > 2:
                raise CommandError('现存与新增候选合计不能超过 2 人（含停用）。')
            Operator.objects.using('default').bulk_create(additions)
        self.stdout.write(self.style.SUCCESS(f'候选初始化成功：新增 {len(additions)} 人；旧资料及停用状态保持不变。'))
