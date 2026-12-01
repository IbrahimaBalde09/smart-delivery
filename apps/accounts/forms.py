from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.core.cache import cache

from apps.logistics.models import Vehicle

from .models import generate_password, profile_of, suggest_username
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
    phone = forms.CharField(label="Téléphone", max_length=30, required=False,
                            help_text="Utile pour joindre un chauffeur en tournée.")
    vehicles = forms.ModelMultipleChoiceField(
        label="Véhicule(s) attribué(s)",
        queryset=Vehicle.objects.select_related("depot").order_by("depot__name", "name"),
        required=False,
        help_text="Le chauffeur verra les tournées de ces véhicules. Maintenez Ctrl pour en choisir plusieurs.",
        widget=forms.SelectMultiple(attrs={"size": 6}),
    )

    class Meta:
        model = User
        fields = ["first_name", "last_name", "username", "email"]
        labels = {"username": "Identifiant de connexion", "first_name": "Prénom", "last_name": "Nom", "email": "E-mail"}
        help_texts = {"username": "Proposé automatiquement à partir du prénom et du nom (modifiable)."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True
        self.fields["vehicles"].label_from_instance = lambda v: (
            f"{v.name} · {v.registration_number}" + (f" (déjà attribué à {v.driver.get_full_name() or v.driver.username})"
                                                    if v.driver_id and v.driver_id != getattr(self.instance, "pk", None) else "")
        )
        self.fields["vehicles"].queryset = self.fields["vehicles"].queryset.select_related("driver")
        for name, field in self.fields.items():
            if name not in ("role", "password_mode"):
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

    def save_profile(self, user, must_change=None):
        profile = profile_of(user)
        profile.phone = self.cleaned_data.get("phone", "")
        if must_change is not None:
            profile.must_change_password = must_change
        profile.save()


PASSWORD_MODES = [
    ("generate", "Générer un mot de passe automatiquement (recommandé)"),
    ("manual", "Le choisir moi-même"),
]


class UserCreateForm(_UserBaseForm):
    password_mode = forms.ChoiceField(label="Mot de passe", choices=PASSWORD_MODES, initial="generate",
                                      widget=forms.RadioSelect)
    password1 = forms.CharField(label="Mot de passe choisi", required=False,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
                                help_text="10 caractères minimum, pas uniquement des chiffres ni un mot courant.")
    password2 = forms.CharField(label="Confirmation", required=False,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].required = False

    def clean_username(self):
        username = (self.cleaned_data.get("username") or "").strip()
        if username and User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Cet identifiant est déjà utilisé : choisissez-en un autre ou laissez vide.")
        return username

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("username"):
            cleaned["username"] = suggest_username(cleaned.get("first_name", ""), cleaned.get("last_name", ""))
            self.instance.username = cleaned["username"]
        if cleaned.get("password_mode") == "manual":
            p1, p2 = cleaned.get("password1"), cleaned.get("password2")
            if not p1:
                self.add_error("password1", "Saisissez le mot de passe, ou choisissez la génération automatique.")
            elif p1 != p2:
                self.add_error("password2", "Les deux mots de passe ne correspondent pas.")
            else:
                user = User(username=cleaned.get("username"), first_name=cleaned.get("first_name") or "",
                            last_name=cleaned.get("last_name") or "", email=cleaned.get("email") or "")
                try:
                    password_validation.validate_password(p1, user)
                except forms.ValidationError as error:
                    self.add_error("password1", error)
        return cleaned

    def save(self, commit=True):
        """Crée le compte ; retourne (utilisateur, mot de passe généré ou None)."""
        user = super().save(commit=False)
        user.username = self.cleaned_data["username"]
        generated = None
        if self.cleaned_data["password_mode"] == "generate":
            generated = generate_password()
            user.set_password(generated)
        else:
            user.set_password(self.cleaned_data["password1"])
        user.save()
        # Mot de passe connu de l'administrateur : la personne devra le changer à sa 1re connexion.
        self.save_profile(user, must_change=True)
        return user, generated


class UserEditForm(_UserBaseForm):
    is_active = forms.BooleanField(label="Compte actif", required=False,
                                   help_text="Décocher bloque la connexion sans supprimer l'historique.")
    reset_password = forms.BooleanField(
        label="Générer un nouveau mot de passe", required=False,
        help_text="En cas d'oubli : une nouvelle fiche d'accès s'affichera, à remettre à la personne.",
    )

    class Meta(_UserBaseForm.Meta):
        fields = _UserBaseForm.Meta.fields + ["is_active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["phone"].initial = profile_of(self.instance).phone

    def save(self, commit=True):
        """Enregistre ; retourne (utilisateur, mot de passe généré ou None)."""
        user = super().save(commit=False)
        generated = None
        if self.cleaned_data.get("reset_password"):
            generated = generate_password()
            user.set_password(generated)
        user.save()
        self.save_profile(user, must_change=True if generated else None)
        return user, generated
