"""Rôles de l'application et règles d'accès, regroupés en un seul endroit.

* **Administrateur** : tout, y compris utilisateurs, dépôts, véhicules et mise à jour de l'IA ;
* **Planificateur** : toute l'activité (commandes, optimisations, tournées, IA) ;
* **Chauffeur** : uniquement ses tournées et ses feuilles de route.

Un superutilisateur Django est toujours administrateur.
"""

from __future__ import annotations

ADMIN = "admin"
PLANNER = "planner"
DRIVER = "driver"

# Groupes Django correspondants (noms lisibles dans l'administration)
GROUPS = {
    ADMIN: "Administrateur",
    PLANNER: "Planificateur",
    DRIVER: "Chauffeur",
}
LABELS = {
    ADMIN: "Administrateur",
    PLANNER: "Planificateur",
    DRIVER: "Chauffeur",
}
DESCRIPTIONS = {
    ADMIN: "Tout l'application, y compris les utilisateurs, dépôts, véhicules et la mise à jour de l'IA.",
    PLANNER: "Commandes, optimisations, tournées, prévisions et IA. Pas de gestion des utilisateurs ni du parc.",
    DRIVER: "Uniquement ses tournées et ses feuilles de route, sur téléphone ou papier.",
}

# Pages (namespace:nom) autorisées à chaque rôle, en plus des pages publiques.
DRIVER_PAGES = {
    "accounts:my_routes",
    "accounts:logout",
    "accounts:password_change",
    "accounts:password_change_done",
    "routing:route_sheet",
    "assistant:ask",
    "assistant:suggestions",
    "tracking:driver_route",
    "tracking:route_action",
    "tracking:stop_action",
    "tracking:proof",
}
ADMIN_ONLY_PAGES = {
    "accounts:user_list",
    "accounts:user_create",
    "accounts:user_edit",
    "accounts:user_credentials",
    "logistics:depot_create",
    "logistics:depot_edit",
    "logistics:vehicle_create",
    "logistics:vehicle_edit",
    "routing:ai_retrain",
}
PUBLIC_PAGES = {"accounts:login"}


def role_of(user) -> str | None:
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return None
    if user.is_superuser:
        return ADMIN
    names = set(user.groups.values_list("name", flat=True))
    for role in (ADMIN, PLANNER, DRIVER):
        if GROUPS[role] in names:
            return role
    return None


def can_access(role: str | None, page: str) -> bool:
    if page in PUBLIC_PAGES:
        return True
    if role is None:
        return False
    if role == DRIVER:
        return page in DRIVER_PAGES
    if page in ADMIN_ONLY_PAGES:
        return role == ADMIN
    return True


def home_for(role: str | None) -> str:
    return "accounts:my_routes" if role == DRIVER else "dashboard"


def ensure_groups(**kwargs):
    """Crée les groupes de rôles s'ils n'existent pas (appelé après chaque migration)."""
    from django.contrib.auth.models import Group

    for name in GROUPS.values():
        Group.objects.get_or_create(name=name)


def set_role(user, role: str) -> None:
    from django.contrib.auth.models import Group

    ensure_groups()
    user.groups.remove(*Group.objects.filter(name__in=GROUPS.values()))
    user.groups.add(Group.objects.get(name=GROUPS[role]))
    # L'accès à l'administration Django est réservé aux administrateurs.
    user.is_staff = role == ADMIN or user.is_superuser
    user.save(update_fields=["is_staff"])
