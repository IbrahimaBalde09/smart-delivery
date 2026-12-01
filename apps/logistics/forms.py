from django import forms

from .models import Depot, Order, Vehicle


class DepotForm(forms.ModelForm):
    class Meta:
        model = Depot
        fields = [
            "name",
            "address",
            "city",
            "postal_code",
            "country",
            "latitude",
            "longitude",
            "is_active",
        ]
        labels = {
            "name": "Nom du dépôt",
            "address": "Adresse",
            "city": "Ville",
            "postal_code": "Code postal",
            "country": "Pays",
            "latitude": "Latitude",
            "longitude": "Longitude",
            "is_active": "Dépôt actif",
        }


class VehicleForm(forms.ModelForm):
    class Meta:
        model = Vehicle
        fields = [
            "name",
            "registration_number",
            "capacity_kg",
            "capacity_volume_m3",
            "max_stops",
            "depot",
            "is_available",
        ]
        labels = {
            "name": "Nom du véhicule",
            "registration_number": "Immatriculation",
            "capacity_kg": "Capacité en kg",
            "capacity_volume_m3": "Volume en m³",
            "max_stops": "Nombre maximum d’arrêts",
            "depot": "Dépôt",
            "is_available": "Disponible",
        }


class OrderForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = [
            "reference",
            "customer_name",
            "customer_phone",
            "delivery_address",
            "delivery_city",
            "delivery_postal_code",
            "delivery_country",
            "latitude",
            "longitude",
            "demand_kg",
            "volume_m3",
            "service_time_minutes",
            "delivery_date",
            "time_window_start",
            "time_window_end",
            "status",
            "notes",
            "depot",
        ]
        labels = {
            "reference": "Référence",
            "customer_name": "Nom du client",
            "customer_phone": "Téléphone du client",
            "delivery_address": "Adresse de livraison",
            "delivery_city": "Ville de livraison",
            "delivery_postal_code": "Code postal de livraison",
            "delivery_country": "Pays de livraison",
            "latitude": "Latitude",
            "longitude": "Longitude",
            "demand_kg": "Poids demandé en kg",
            "volume_m3": "Volume en m³",
            "service_time_minutes": "Temps de service en minutes",
            "delivery_date": "Date de livraison",
            "time_window_start": "Début du créneau horaire",
            "time_window_end": "Fin du créneau horaire",
            "status": "Statut",
            "notes": "Notes",
            "depot": "Dépôt",
        }
        widgets = {
            "delivery_date": forms.DateInput(attrs={"type": "date"}),
            "time_window_start": forms.TimeInput(attrs={"type": "time"}),
            "time_window_end": forms.TimeInput(attrs={"type": "time"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }


class OrderCSVImportForm(forms.Form):
    csv_file = forms.FileField(label="Fichier CSV")