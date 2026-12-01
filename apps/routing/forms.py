from datetime import date

from django import forms

from apps.logistics.models import Depot

from .models import OptimizationJob


class OptimizationLaunchForm(forms.ModelForm):
    name = forms.CharField(
        label="Nom",
        max_length=120,
        required=False,
        help_text="Facultatif : généré automatiquement.",
    )

    class Meta:
        model = OptimizationJob
        fields = ["depot", "delivery_date", "objective", "time_limit_seconds", "use_ai", "name"]
        widgets = {
            "delivery_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "objective": forms.RadioSelect,
            "time_limit_seconds": forms.NumberInput(attrs={"min": 2, "max": 120, "step": 1}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["depot"].queryset = Depot.objects.filter(is_active=True)
        self.fields["delivery_date"].initial = date.today()
        self.fields["time_limit_seconds"].min_value = 2
        self.fields["time_limit_seconds"].max_value = 120
        for name, field in self.fields.items():
            if name == "use_ai":
                field.widget.attrs.setdefault("class", "checkbox")
            elif name != "objective":
                field.widget.attrs.setdefault("class", "input")

    def clean_time_limit_seconds(self):
        value = self.cleaned_data["time_limit_seconds"]
        if not 2 <= value <= 120:
            raise forms.ValidationError("Entre 2 et 120 secondes.")
        return value

    def save(self, commit=True):
        job = super().save(commit=False)
        if not job.name:
            job.name = f"{job.depot.city} · {job.delivery_date:%d/%m/%Y} · {job.get_objective_display()}"
        if commit:
            job.save()
        return job
