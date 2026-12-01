from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.core.cache import cache

from apps.logistics.models import Vehicle

from .roles import ADMIN, DRIVER, LABELS, PLANNER

MAX_FAILED_LOGINS = 5
LOCKOUT_SECONDS = 15 * 60


def _client_ip(request) -> str:
    return (request.META.get("REMOTE_ADDR") or "inconnue") if request else "inconnue"


class LockoutAuthenticationForm(AuthenticationForm):
    """Connexion avec blocage temporaire après plusieurs mots de passe erronés."""

    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "Identifiant ou mot de passe incorrect.",
        "inactive": "Ce compte est désactivé. Contactez un administrateur.",
        "locked": "Trop de tentatives échouées. Réessayez dans 15 minutes.",
    }

    def __init__(self, request=None, *args, **kwargs):
        super().__init__(request, *args, **kwargs)
        self.fields["username"].widget.attrs.update({"class": "input", "autofocus": True, "autocomplete": "username"})
        self.fields["password"].widget.attrs.update({"class": "input", "autocomplete": "current-password"})
        self.fields["username"].label = "Identifiant"

    def _key(self):
        username = (self.data.get("username") or "").strip().lower()
        return f"login-failures:{username}:{_client_ip(self.request)}"

    def clean(self):
        key = self._key()
        if cache.get(key, 0) >= MAX_FAILED_LOGINS:
            raise forms.ValidationError(self.error_messages["locked"], code="locked")
        try:
            cleaned = super().clean()
        except forms.ValidationError:
            failures = cache.get(key, 0) + 1
            cache.set(key, failures, LOCKOUT_SECONDS)
            raise
        cache.delete(key)
        return cleaned


ROLE_CHOICES = [(role, LABELS[role]) for role in (PLANNER, DRIVER, ADMIN)]


class _UserBaseForm(forms.ModelForm):
    role = forms.ChoiceField(label="Rôle", choices=ROLE_CHOICES, widget=forms.RadioSelect)
    vehicles = forms.ModelMultipleChoiceField(
        label="Véhicule(s) attribué(s)",
        queryset=Vehicle.objects.select_related("depot").order_by("depot__name", "name"),
        required=False,
        help_text="Pour un chauffeur : il verra les tournées de ces véhicules.",
        widget=forms.SelectMultiple(attrs={"size": 6}),
    )

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "email"]
        labels = {"username": "Identifiant", "first_name": "Prénom", "last_name": "Nom", "email": "E-mail"}
        help_texts = {"username": "Lettres, chiffres et @ . + - _ uniquement."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["vehicles"].label_from_instance = lambda v: f"{v.name} · {v.registration_number}"
        for name, field in self.fields.items():
            if name != "role":
                field.widget.attrs.setdefault("class", "input")

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("role") == DRIVER and not cleaned.get("vehicles"):
            self.add_error("vehicles", "Attribuez au moins un véhicule à un chauffeur.")
        return cleaned

    def save_vehicles(self, user):
        Vehicle.objects.filter(driver=user).exclude(pk__in=[v.pk for v in self.cleaned_data["vehicles"]]).update(driver=None)
        if self.cleaned_data["role"] == DRIVER:
            Vehicle.objects.filter(pk__in=[v.pk for v in self.cleaned_data["vehicles"]]).update(driver=user)
        else:
            Vehicle.objects.filter(driver=user).update(driver=None)


class UserCreateForm(_UserBaseForm):
    password1 = forms.CharField(label="Mot de passe", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
                                help_text="10 caractères minimum, pas uniquement des chiffres ni un mot courant.")
    password2 = forms.CharField(label="Confirmation", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get("password1"), cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "Les deux mots de passe ne correspondent pas.")
        if p1:
            user = User(username=cleaned.get("username"), first_name=cleaned.get("first_name") or "",
                        last_name=cleaned.get("last_name") or "", email=cleaned.get("email") or "")
            try:
                password_validation.validate_password(p1, user)
            except forms.ValidationError as error:
                self.add_error("password1", error)
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password1"])
        user.save()
        return user


class UserEditForm(_UserBaseForm):
    is_active = forms.BooleanField(label="Compte actif", required=False,
                                   help_text="Décocher bloque la connexion sans supprimer l'historique.")
    new_password = forms.CharField(
        label="Nouveau mot de passe", required=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Laisser vide pour ne pas le changer.",
    )

    class Meta(_UserBaseForm.Meta):
        fields = _UserBaseForm.Meta.fields + ["is_active"]

    def clean_new_password(self):
        password = self.cleaned_data.get("new_password")
        if password:
            password_validation.validate_password(password, self.instance)
        return password

    def save(self, commit=True):
        user = super().save(commit=False)
        if self.cleaned_data.get("new_password"):
            user.set_password(self.cleaned_data["new_password"])
        user.save()
        return user
