from django import forms

from .models import Depot, Order, Vehicle


class StyledModelForm(forms.ModelForm):
    """Ajoute les classes CSS de l'interface à tous les champs."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault("class", "checkbox")
            else:
                widget.attrs.setdefault("class", "input")


TIME = forms.TimeInput(attrs={"type": "time"}, format="%H:%M")


class DepotForm(StyledModelForm):
    class Meta:
        model = Depot
        fields = [
            "name", "address", "postal_code", "city", "country",
            "opening_time", "closing_time", "latitude", "longitude", "is_active",
        ]
        widgets = {"opening_time": TIME, "closing_time": TIME}
        help_texts = {"latitude": "Laisser vide : géocodage automatique (API Adresse)."}


class VehicleForm(StyledModelForm):
    class Meta:
        model = Vehicle
        fields = [
            "name", "registration_number", "kind", "depot",
            "capacity_kg", "capacity_volume_m3", "max_stops",
            "shift_start", "shift_end", "cost_per_km", "fixed_cost", "co2_g_per_km",
            "driver", "is_available",
        ]
        widgets = {"shift_start": TIME, "shift_end": TIME}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from django.contrib.auth.models import User

        from apps.accounts.roles import GROUPS

        self.fields["driver"].queryset = User.objects.filter(is_active=True, groups__name=GROUPS["driver"]).order_by("username")
        self.fields["driver"].label_from_instance = lambda u: u.get_full_name() or u.username


class OrderForm(StyledModelForm):
    class Meta:
        model = Order
        fields = [
            "reference", "customer_name", "customer_phone",
            "delivery_address", "delivery_postal_code", "delivery_city", "delivery_country",
            "depot", "delivery_date", "time_window_start", "time_window_end",
            "demand_kg", "volume_m3", "service_time_minutes", "priority", "status",
            "latitude", "longitude", "notes",
        ]
        widgets = {
            "delivery_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "time_window_start": TIME,
            "time_window_end": TIME,
            "notes": forms.Textarea(attrs={"rows": 3}),
        }
        help_texts = {"latitude": "Laisser vide : géocodage automatique (API Adresse)."}


class OrderCSVImportForm(forms.Form):
    csv_file = forms.FileField(
        label="Fichier CSV",
        widget=forms.ClearableFileInput(attrs={"class": "input", "accept": ".csv"}),
    )
