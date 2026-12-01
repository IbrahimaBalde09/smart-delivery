"""Contrôle d'accès central : toute page exige une connexion et un rôle autorisé."""

from django.contrib import messages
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
    # Pages accessibles tant que le mot de passe provisoire n'a pas été changé.
    FIRST_LOGIN_PAGES = {"accounts:password_change", "accounts:password_change_done", "accounts:logout",
                         "accounts:login", "assistant:ask", "assistant:suggestions"}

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
            if request.user.is_authenticated and page not in self.FIRST_LOGIN_PAGES and self._must_change(request.user):
                messages.info(request, "Bienvenue ! Pour votre sécurité, choisissez votre propre mot de passe avant de continuer.")
                return redirect("accounts:password_change")
            return None
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if role == DRIVER and page == "dashboard":
            return redirect(home_for(role))
        return render(request, "403.html", {"role": role, "page": page}, status=403)

    @staticmethod
    def _must_change(user) -> bool:
        from .models import Profile

        return Profile.objects.filter(user=user, must_change_password=True).exists()
