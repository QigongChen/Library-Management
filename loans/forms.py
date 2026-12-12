from django import forms
from students.forms import StudentForm
from library_core.errors import invalid, DomainError
from library_core.serialization import MAX_ID


def html_id(value):
    if type(value) is not str or not value.isascii() or not value.isdecimal() or len(value) > 19:
        raise invalid('ID必须为有界ASCII正整数。')
    identifier = int(value)
    if not 0 < identifier <= MAX_ID:
        raise invalid('ID超出范围。')
    return identifier


class BorrowForm(StudentForm):
    # Reuse the shared request/versions/operator parsing without registration fields.
    class_name = None
    student_no = None
    name = None
    copy_id = forms.CharField(widget=forms.HiddenInput, strip=False)
    student_id = forms.CharField(widget=forms.HiddenInput, strip=False)

    def clean_copy_id(self):
        return self._id('copy_id')

    def clean_student_id(self):
        return self._id('student_id')

    def _id(self, field):
        try:
            return html_id(self.cleaned_data[field])
        except DomainError as error:
            raise forms.ValidationError(error.message) from None


class RenewForm(BorrowForm):
    copy_id = None
    student_id = None
    loan_id = forms.CharField(widget=forms.HiddenInput, strip=False)

    def clean_loan_id(self):
        return self._id('loan_id')


class MarkLostForm(RenewForm):
    pass


class ReturnForm(RenewForm):
    return_condition = forms.ChoiceField(label='归还状况', choices=[
        ('', '请选择归还状况'), ('GOOD', '完好'), ('DAMAGED', '破损')])
    damage_note = forms.CharField(label='破损备注', required=False, strip=False,
        widget=forms.Textarea(attrs={'rows': 3}), help_text='破损归还必填，去除首尾空白后最多1000字符。')


class RepairForm(BorrowForm):
    student_id = None
