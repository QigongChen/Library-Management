from uuid import uuid4

from django import forms

from accounts.forms import OperatorSelectionForm
from library_core.errors import DomainError, invalid
from library_core.serialization import MAX_ID, request_uuid, versions_object


class UndoForm(OperatorSelectionForm):
    """Reason plus the previewed request identity; the reason itself is parsed
    by the UNDO policy so one authority trims and bounds it."""

    target_operation_id = forms.CharField(widget=forms.HiddenInput, strip=False)
    reason = forms.CharField(label='撤销原因', required=False, strip=False,
        widget=forms.Textarea(attrs={'rows': 3}),
        help_text='去除首尾空白后 1–1000 字符，写入收据与历史。')
    request_id = forms.CharField(widget=forms.HiddenInput, strip=False)
    expected_versions = forms.CharField(widget=forms.HiddenInput, initial='{}')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            self.initial['request_id'] = str(uuid4())

    def clean_target_operation_id(self):
        try:
            return _identifier(self.cleaned_data['target_operation_id'])
        except DomainError as error:
            raise forms.ValidationError(error.message) from None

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


def _identifier(value):
    if (type(value) is not str or not value.isascii() or not value.isdecimal()
            or len(value) > 19):
        raise invalid('操作编号必须为有界ASCII正整数。')
    identifier = int(value)
    if not 0 < identifier <= MAX_ID:
        raise invalid('操作编号超出范围。')
    return identifier
