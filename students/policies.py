"""Student policies run exclusively inside the shared command/query boundaries."""
from library_core.commands import Mutation
from library_core.errors import DomainError, invalid
from loans.references import effective_references
from .models import Student

FIELD_LIMITS = {'class_name': 64, 'student_no': 32, 'name': 100}
ACK_FIELD = 'same_entity_ack'
# The only field a re-registration may correct; the class+number key never moves.
CORRECTABLE_FIELDS = ('name',)
PAGE_SIZE = 20
# One shared definition of the two-copy limit; undo previews reuse it read-only.
ACTIVE_LOAN_LIMIT = 2


def text_field(value, field, *, required=False):
    if type(value) is not str:
        raise invalid('请输入文本。', field=field)
    value = value.strip()
    if required and not value:
        raise invalid('此项不能为空。', field=field)
    if len(value) > FIELD_LIMITS[field]:
        raise invalid(f'最多输入 {FIELD_LIMITS[field]} 个字符。', field=field)
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise invalid('不能包含控制字符。', field=field)
    return value


class RegisterStudent:
    def validate(self, payload):
        return registration(payload)

    def apply(self, prepared, expected_versions, identity):
        if expected_versions:
            return self._reregister(prepared, expected_versions)
        if prepared.pop('same_entity_ack', None):
            raise invalid('首次登记不接受同一对象声明。', field='same_entity_ack')
        # execute already owns the IMMEDIATE write lock, including this check.
        if Student.objects.using('default').filter(
                class_name=prepared['class_name'], student_no=prepared['student_no']).exists():
            raise DomainError('INVALID_INPUT', '该班级的学号已登记。', status=409,
                              field_errors={'student_no': ['该班级的学号已登记。']})
        student = Student.objects.using('default').create(**prepared)
        key = f'STUDENT:{student.pk}'
        return Mutation(
            after_fields={key: dict(prepared, is_effective=student.is_effective)}, resources=(('STUDENT', student.pk),),
            affected_ids={'copy_ids': [], 'student_ids': [student.pk], 'loan_ids': []},
            versions={key: student.version}, message='学生登记成功。')

    def _reregister(self, prepared, expected_versions):
        """Re-activate the archived row of the same student; never insert a second one."""
        if len(expected_versions) != 1:
            raise invalid('重新登记必须且只能提供一个资源版本。', field='expected_versions')
        key, _ = next(iter(expected_versions.items()))
        prefix, _, identifier = key.partition(':')
        if (prefix != 'STUDENT' or not identifier.isascii()
                or not identifier.isdecimal() or len(identifier) > 19):
            raise invalid('重新登记必须提供该学生的 STUDENT 版本。', field='expected_versions')
        if not prepared.get(ACK_FIELD):
            raise invalid('重新登记必须先声明登记的是同一名学生。', field=ACK_FIELD)
        student = Student.objects.using('default').filter(pk=int(identifier)).first()
        if student is None:
            raise DomainError('NOT_FOUND', '学生资料不存在，无法重新登记。', status=404)
        if (student.class_name, student.student_no) != (prepared['class_name'], prepared['student_no']):
            raise invalid('班级或学号与要重新登记的学生不一致。', field='student_no')
        if expected_versions[key] != student.version:
            raise DomainError('STALE_VERSION', '资料已变化，请刷新并重新确认。', status=409)
        if student.is_effective:
            raise DomainError('INVALID_INPUT', '该学生资料仍然有效，无需重新登记。', status=409)
        if effective_references(student_id=student.pk):
            raise DomainError('DEPENDENCY_EXISTS', '该学生仍有未撤销的借阅记录（含已归还、遗失），请先逐笔撤销后再重新登记。',
                              status=409)
        before, after, changed = {}, {}, {}
        for field in CORRECTABLE_FIELDS:
            if getattr(student, field) != prepared[field]:
                before[field] = getattr(student, field)
                after[field] = prepared[field]
                changed[field] = prepared[field]
        before['is_effective'] = student.is_effective
        after['is_effective'] = True
        for field, value in changed.items():
            setattr(student, field, value)
        student.is_effective = True
        student.version += 1
        student.save(using='default', update_fields=[*changed, 'is_effective', 'version'])
        return Mutation(before_fields={key: before}, after_fields={key: after},
                        resources=(('STUDENT', student.pk),),
                        affected_ids={'copy_ids': [], 'student_ids': [student.pk], 'loan_ids': []},
                        versions={key: student.version}, message='学生重新登记成功。')


def registration(payload):
    if set(payload) - (set(FIELD_LIMITS) | {ACK_FIELD}) or not set(FIELD_LIMITS) <= set(payload):
        raise invalid('登记必须提供班级、学号和姓名。')
    prepared, errors = {}, {}
    for field in FIELD_LIMITS:
        try:
            prepared[field] = text_field(payload[field], field, required=True)
        except DomainError as error:
            errors.update(error.field_errors)
    acknowledgement = payload.get(ACK_FIELD, False)
    if type(acknowledgement) is not bool:
        errors[ACK_FIELD] = ['同一对象声明只能是布尔值。']
    if errors:
        raise DomainError('INVALID_INPUT', '请检查登记资料。', field_errors=errors)
    if acknowledgement:
        prepared[ACK_FIELD] = True
    return prepared


def loan_projection_source(student_ids, today):
    """Materialize real ACTIVE facts in the caller's existing read snapshot."""
    from loans.models import Loan
    return list(Loan.objects.using('read').filter(student_id__in=student_ids, status='ACTIVE')
                .values('student_id', 'status', 'due_on'))


def borrow_eligibility(loans, today):
    dates = sorted(loan['due_on'] for loan in loans if loan['status'] == 'ACTIVE')
    overdue = [day.isoformat() for day in dates if day < today]
    code = 'OVERDUE_BLOCKED' if overdue else ('LIMIT_REACHED' if len(dates) >= ACTIVE_LOAN_LIMIT else None)
    if overdue:
        message = '当前逾期阻断借出；逾期到期日：' + '、'.join(overdue) + '。请先处理逾期。'
    elif code:
        message = '借阅额度已满，上限两册。请先释放额度。'
    else:
        message = '当前可借，借阅上限两册。'
    return {'active_due_dates': [day.isoformat() for day in dates],
            'overdue_due_dates': overdue, 'borrow_block_code': code,
            'borrow_eligibility_message': message}


def project_student(student, loans, today):
    active = [loan for loan in loans if loan['student_id'] == student.pk and loan['status'] == 'ACTIVE']
    return {'student_id': student.pk, 'class_name': student.class_name,
            'student_no': student.student_no, 'name': student.name, 'version': student.version,
            'active_loan_count': len(active),
            'has_overdue': any(loan['due_on'] < today for loan in active),
            **borrow_eligibility(active, today)}


def list_students(filters, account, instant, beijing_today):
    from catalog.validation import positive_page
    if set(filters) - (set(FIELD_LIMITS) | {'page', 'page_size'}):
        raise invalid('未知查询条件。')
    normalized = {field: text_field(filters.get(field, ''), field) for field in FIELD_LIMITS}
    page = positive_page(filters.get('page', 1), 'page')
    page_size = min(positive_page(filters.get('page_size', 20), 'page_size'), 100)
    students = Student.objects.using('read').filter(is_effective=True)
    for field in ('class_name', 'student_no'):
        if normalized[field]:
            students = students.filter(**{field: normalized[field]})
    if normalized['name']:
        students = students.filter(name__contains=normalized['name'])
    total = students.count()
    start = (page - 1) * page_size
    records = list(students.order_by('-id')[start:start + page_size])
    loans = list(loan_projection_source([student.pk for student in records], beijing_today))
    return {'as_of': instant.isoformat(), 'today': beijing_today.isoformat(),
            'items': [project_student(student, loans, beijing_today) for student in records],
            'total': total, 'page': page, 'page_size': page_size}
