"""Contrôle d'accès central : toute page exige une connexion et un rôle autorisé."""

from django.contrib.auth.views import redirect_to_login
from django.shortcuts import redirect, render

from .roles import DRIVER, can_access, home_for, role_of


class AccessControlMiddleware:
    """À placer après AuthenticationMiddleware.

    * pages publiques (connexion) : libres ;
    * fichiers statiques, administration Django (sa propre connexion) et API
      (permissions DRF, réponses 401/403 en JSON) : gérés ailleurs ;
    * sinon : connexion obligatoire, puis vérification du rôle.
    """

    EXEMPT_PREFIXES = ("/static/", "/admin/", "/api/", "/favicon")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.role = role_of(request.user)
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if request.path.startswith(self.EXEMPT_PREFIXES):
            return None
        match = request.resolver_match
        page = f"{match.namespace}:{match.url_name}" if match and match.namespace else (match.url_name if match else "")
        role = request.role

        if can_access(role, page):
            return None
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if role == DRIVER and page == "dashboard":
            return redirect(home_for(role))
        return render(request, "403.html", {"role": role, "page": page}, status=403)
