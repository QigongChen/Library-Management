import json
import tempfile
from pathlib import Path

from django.core.management.base import CommandError
from django.test import SimpleTestCase

from accounts.management.commands.init_operators import load_candidates
from catalog.validation import text_field as copy_text
from history.commands import undo_payload
from library_core.errors import DomainError
from library_core.text import business_text
from loans.commands import Return
from students.policies import text_field as student_text


class BusinessTextTests(SimpleTestCase):
    def test_every_unicode_control_is_rejected_by_each_business_boundary(self):
        validators = (
            lambda text: copy_text(text, 'title'),
            lambda text: student_text(text, 'name'),
            lambda text: Return().validate({'loan_id': 1, 'return_condition': 'DAMAGED', 'damage_note': text}),
            lambda text: undo_payload({'target_operation_id': 1, 'reason': text}),
        )
        for number in (*range(32), *range(127, 160)):
            text = '前' + chr(number) + '后'
            for validate in validators:
                with self.subTest(control=number, validate=validate), self.assertRaises(DomainError):
                    validate(text)

    def test_edge_whitespace_is_trimmed_and_valid_text_is_preserved(self):
        for value in ('中文', '007', '带 空格', '组合e\u0301', '书\u200d目'):
            self.assertEqual(business_text(' \n\t' + value + '\u3000', 'text'), value)
        self.assertEqual(copy_text(' ' + '书' * 200 + ' ', 'title'), '书' * 200)

    def test_non_strings_are_rejected(self):
        for value in (None, 1, True, [], {}):
            with self.subTest(value=value), self.assertRaises(DomainError):
                business_text(value, 'text')

    def test_operator_configuration_uses_the_same_rule(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'operators.json'
            for field in ('name', 'student_no'):
                for control in ('\x00', '\t', '\x7f', '\x85'):
                    record = dict(name='模拟', student_no='007')
                    record[field] = '前' + control + '后'
                    path.write_text(json.dumps([record]), encoding='utf-8')
                    with self.subTest(field=field, control=repr(control)), self.assertRaises(CommandError):
                        load_candidates(path)
