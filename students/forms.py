from uuid import uuid4

from django import forms

from accounts.forms import OperatorSelectionForm
from library_core.errors import DomainError
from library_core.serialization import request_uuid, versions_object
from .policies import registration


class StudentForm(OperatorSelectionForm):
    # Keep submitted strings intact for the request digest. Domain validation
    # trims a separate copy, shared with direct service callers.
    class_name = forms.CharField(label='班级', strip=False, required=False, help_text='去除首尾空白后最多64字符。')
    student_no = forms.CharField(label='学号', strip=False, required=False, help_text='去除首尾空白后最多32字符。')
    name = forms.CharField(label='姓名', strip=False, required=False, help_text='去除首尾空白后最多100字符。')
    request_id = forms.CharField(widget=forms.HiddenInput, strip=False)
    expected_versions = forms.CharField(widget=forms.HiddenInput, initial='{}')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            self.initial['request_id'] = str(uuid4())

    def clean_request_id(self):
        try:
            return request_uuid(self.cleaned_data['request_id'])
        except DomainError as error:
            raise forms.ValidationError(error.message) from None

    def clean_expected_versions(self):
        try:
            return versions_object(self.cleaned_data['expected_versions'])
        except DomainError as error:
            raise forms.ValidationError(error.message) from None

    def clean(self):
        cleaned = super().clean()
        if all(field in cleaned for field in ('class_name', 'student_no', 'name')):
            try:
                registration({field: cleaned[field] for field in ('class_name', 'student_no', 'name')})
            except DomainError as error:
                for field, messages in error.field_errors.items():
                    self.add_error(field, messages)
        return cleaned
