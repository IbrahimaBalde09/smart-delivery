from rest_framework.permissions import BasePermission

from .roles import ADMIN, PLANNER, role_of


class IsPlannerOrAdmin(BasePermission):
    """API réservée aux planificateurs et administrateurs connectés."""

    message = "Accès réservé aux planificateurs et administrateurs."

    def has_permission(self, request, view):
        return role_of(request.user) in (PLANNER, ADMIN)
