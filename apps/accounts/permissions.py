from rest_framework.permissions import BasePermission

from .roles import ADMIN, PLANNER, role_of


class IsPlannerOrAdmin(BasePermission):
    """API réservée aux planificateurs et administrateurs connectés."""

    message = "Accès réservé aux planificateurs et administrateurs."

    def has_permission(self, request, view):
        if role_of(request.user) not in (PLANNER, ADMIN):
            return False
        # Mot de passe provisoire pas encore changé : pas d'accès à l'API.
        from .models import Profile

        return not Profile.objects.filter(user=request.user, must_change_password=True).exists()
