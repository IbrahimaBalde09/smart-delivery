import secrets
import unicodedata

from django.conf import settings
from django.db import models

# Alphabet sans caractères ambigus (pas de 0/O, 1/l/I) : facile à recopier depuis une fiche papier.
_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


class Profile(models.Model):
    """Informations complémentaires d'un compte."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    phone = models.CharField("téléphone", max_length=30, blank=True)
    must_change_password = models.BooleanField(
        "doit changer son mot de passe", default=False,
        help_text="Vrai après une création ou une réinitialisation par un administrateur.",
    )

    class Meta:
        verbose_name = "profil"

    def __str__(self) -> str:
        return f"Profil de {self.user}"


def profile_of(user) -> Profile:
    profile, _ = Profile.objects.get_or_create(user=user)
    return profile


def generate_password() -> str:
    """Mot de passe solide et lisible, ex. « Kx7m-Pq2v-Zt9a » (≈ 70 bits d'entropie)."""
    while True:
        groups = ["".join(secrets.choice(_ALPHABET) for _ in range(4)) for _ in range(3)]
        password = "-".join(groups)
        # Au moins une majuscule, une minuscule et un chiffre.
        if any(c.isupper() for c in password) and any(c.islower() for c in password) and any(c.isdigit() for c in password):
            return password


def _ascii_slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return "".join(c if c.isalnum() else "-" for c in text).strip("-").replace("--", "-")


def suggest_username(first_name: str, last_name: str, fallback: str = "utilisateur") -> str:
    """« Karim Benali » → « karim.benali », avec un numéro si l'identifiant est déjà pris."""
    from django.contrib.auth.models import User

    parts = [p for p in (_ascii_slug(first_name), _ascii_slug(last_name)) if p]
    base = ".".join(parts) or fallback
    base = base[:140]
    candidate, n = base, 2
    while User.objects.filter(username__iexact=candidate).exists():
        candidate, n = f"{base}{n}", n + 1
    return candidate
