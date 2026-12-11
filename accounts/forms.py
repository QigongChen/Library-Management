from django import forms

from .models import Operator


class OperatorSelectionForm(forms.Form):
    """Include this field in each business form; never seed it from the session."""

    operator_id = forms.ModelChoiceField(
        label='实际管理员',
        queryset=Operator.objects.filter(active=True),
        empty_label='请选择实际管理员',
        error_messages={'required': '请选择实际管理员。', 'invalid_choice': '请选择有效的实际管理员。'},
    )
