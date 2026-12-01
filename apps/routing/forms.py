from django import forms

from apps.logistics.models import Depot


class OptimizationLaunchForm(forms.Form):
    name = forms.CharField(max_length=120)
    delivery_date = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"})
    )
    depot = forms.ModelChoiceField(queryset=Depot.objects.all())