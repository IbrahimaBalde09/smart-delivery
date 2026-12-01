"""Crée les comptes de démonstration (un par rôle + un chauffeur par dépôt).

Les mots de passe sont générés aléatoirement et écrits uniquement dans
`var/demo_credentials.txt` (fichier local, ignoré par Git), jamais affichés.

    python manage.py create_demo_users            # crée les comptes manquants
    python manage.py create_demo_users --reset    # régénère tous les mots de passe
"""

from __future__ import annotations

import secrets
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand

from apps.accounts.roles import ADMIN, DRIVER, LABELS, PLANNER, set_role
from apps.logistics.models import Vehicle

DEMO_USERS = [
    # identifiant, prénom, nom, rôle, préfixe d'immatriculation du véhicule (chauffeurs)
    ("admin.demo", "Alice", "Martin", ADMIN, None),
    ("planif.demo", "Paul", "Bernard", PLANNER, None),
    ("chauffeur.lyon", "Karim", "Benali", DRIVER, "FG-201-LY"),
    ("chauffeur.paris", "Sophie", "Lambert", DRIVER, "FG-201-PA"),
    ("chauffeur.marseille", "Lucas", "Ferrand", DRIVER, "FG-201-MA"),
]


def credentials_path() -> Path:
    return Path(settings.BASE_DIR) / "var" / "demo_credentials.txt"


def _read_existing(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    entries = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "|" in line and not line.startswith("#"):
            parts = [p.strip() for p in line.split("|")]
            if len(parts) >= 3:
                entries[parts[0]] = parts[2]
    return entries


def ensure_demo_users(reset_passwords: bool = False, log=print, fixed_password: str | None = None) -> Path:
    """Crée les comptes de démo. `fixed_password` (ex. variable DEMO_PASSWORD en ligne) impose
    le même mot de passe à tous les comptes de démo, pour qu'il soit consultable dans l'hébergeur."""
    path = credentials_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    known = _read_existing(path)
    lines = []
    for username, first, last, role, plate in DEMO_USERS:
        user, created = User.objects.get_or_create(
            username=username, defaults={"first_name": first, "last_name": last, "email": f"{username}@example.com"}
        )
        if fixed_password:
            if not user.check_password(fixed_password):
                user.set_password(fixed_password)
                user.is_active = True
                user.save()
            known[username] = "(mot de passe DEMO_PASSWORD)"
        elif created or reset_passwords or username not in known:
            password = secrets.token_urlsafe(12)
            user.set_password(password)
            user.is_active = True
            user.save()
            known[username] = password
        set_role(user, role)
        vehicle_info = ""
        if plate:
            Vehicle.objects.filter(driver=user).update(driver=None)
            assigned = Vehicle.objects.filter(registration_number=plate).update(driver=user)
            vehicle_info = plate if assigned else "(véhicule introuvable)"
        lines.append(f"{username} | {LABELS[role]} | {known[username]} | {vehicle_info}")

    if fixed_password:
        # Mot de passe commun imposé par l'hébergeur : rien à écrire dans le fichier local.
        log(f"{len(DEMO_USERS)} comptes de démonstration prêts (mot de passe : variable DEMO_PASSWORD).")
        return path
    path.write_text(
        "# Comptes de démonstration Smart Delivery — fichier local, ne pas partager ni versionner.\n"
        "# identifiant | rôle | mot de passe | véhicule\n" + "\n".join(lines) + "\n",
        encoding="utf-8",
    )
    log(f"{len(DEMO_USERS)} comptes de démonstration prêts. Identifiants : {path}")
    return path


class Command(BaseCommand):
    help = "Crée les comptes de démonstration (administrateur, planificateur, chauffeurs)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Régénère les mots de passe de tous les comptes de démo.")

    def handle(self, *args, **options):
        ensure_demo_users(reset_passwords=options["reset"], log=self.stdout.write)
