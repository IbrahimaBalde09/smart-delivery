from datetime import date, time, timedelta

from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.models import User
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache

from apps.logistics.models import Vehicle
from apps.routing.models import OptimizationJob, Route

from .forms import LockoutAuthenticationForm, UserCreateForm, UserEditForm
from .models import profile_of
from .roles import ADMIN, DESCRIPTIONS, DRIVER, LABELS, PLANNER, home_for, role_of, set_role


class LoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = LockoutAuthenticationForm
    redirect_authenticated_user = True

    def get_success_url(self):
        target = self.get_redirect_url()
        role = role_of(self.request.user)
        # Un chauffeur ne peut ouvrir que ses pages : on ignore un « next » vers ailleurs.
        if target and role != DRIVER and url_has_allowed_host_and_scheme(target, {self.request.get_host()}):
            return target
        return reverse(home_for(role))


class LogoutView(auth_views.LogoutView):
    next_page = reverse_lazy("accounts:login")


class PasswordChangeView(auth_views.PasswordChangeView):
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("accounts:password_change_done")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["must_change"] = profile_of(self.request.user).must_change_password
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        profile = profile_of(self.request.user)
        if profile.must_change_password:
            profile.must_change_password = False
            profile.save(update_fields=["must_change_password"])
        return response

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        for field in form.fields.values():
            field.widget.attrs.setdefault("class", "input")
        return form


class PasswordChangeDoneView(auth_views.PasswordChangeDoneView):
    template_name = "accounts/password_change_done.html"


def my_routes_view(request):
    """Tournées des véhicules attribués au chauffeur connecté (hier, aujourd'hui et à venir)."""
    since = date.today() - timedelta(days=1)
    routes = (
        Route.objects.filter(
            vehicle__driver=request.user,
            optimization_job__status=OptimizationJob.Status.SUCCESS,
            optimization_job__delivery_date__gte=since,
        )
        .select_related("vehicle", "optimization_job__depot")
        .prefetch_related("stops")
        .order_by("optimization_job__delivery_date", "start_time")
    )
    # Si plusieurs optimisations existent pour le même véhicule et le même jour, on garde la plus récente.
    latest = {}
    for route in routes.order_by("-optimization_job__created_at"):
        latest.setdefault((route.vehicle_id, route.optimization_job.delivery_date), route)
    routes = sorted(latest.values(), key=lambda r: (r.optimization_job.delivery_date, r.start_time or time.min))
    return render(
        request,
        "accounts/my_routes.html",
        {
            "routes": routes,
            "today": date.today(),
            "vehicles": Vehicle.objects.filter(driver=request.user).select_related("depot"),
        },
    )


def user_list_view(request):
    users = User.objects.order_by("-is_active", "username").prefetch_related(
        "groups", Prefetch("vehicles", queryset=Vehicle.objects.order_by("name"))
    )
    users = users.select_related("profile")
    rows = []
    for u in users:
        profile = getattr(u, "profile", None)
        rows.append({"user": u, "role": role_of(u) if u.is_active else None, "vehicles": list(u.vehicles.all()),
                     "phone": profile.phone if profile else "", "must_change": bool(profile and profile.must_change_password)})
    counts = {role: sum(1 for r in rows if r["role"] == role) for role in (ADMIN, PLANNER, DRIVER)}
    return render(
        request,
        "accounts/user_list.html",
        {"rows": rows, "labels": LABELS, "descriptions": DESCRIPTIONS, "counts": counts},
    )


CREDENTIALS_KEY = "new-credentials"


def _remember_credentials(request, user, role, password):
    """Mot de passe conservé en session le temps d'afficher la fiche d'accès une seule fois."""
    request.session[CREDENTIALS_KEY] = {
        "user_id": user.pk, "username": user.username, "password": password,
        "name": user.get_full_name() or user.username, "role": LABELS.get(role, ""),
        "vehicles": [f"{v.name} · {v.registration_number}" for v in Vehicle.objects.filter(driver=user)],
    }


def user_create_view(request):
    role = request.GET.get("role") if request.GET.get("role") in (ADMIN, PLANNER, DRIVER) else PLANNER
    form = UserCreateForm(request.POST or None, initial={"role": role, "password_mode": "generate"})
    if request.method == "POST" and form.is_valid():
        user, generated = form.save()
        role = form.cleaned_data["role"]
        set_role(user, role)
        form.save_vehicles(user)
        if generated:
            _remember_credentials(request, user, role, generated)
            return redirect("accounts:user_credentials")
        messages.success(request, f"Compte « {user.username} » créé ({LABELS[role].lower()}). "
                                  "La personne devra changer son mot de passe à sa première connexion.")
        return redirect("accounts:user_list")
    titles = {DRIVER: "Nouveau chauffeur", PLANNER: "Nouveau planificateur", ADMIN: "Nouvel administrateur"}
    return render(request, "accounts/user_form.html",
                  {"form": form, "title": titles.get(form["role"].value(), "Nouvel utilisateur"), "descriptions": DESCRIPTIONS,
                   "creating": True})


@never_cache
def user_credentials_view(request):
    """Fiche d'accès à remettre : affichée une seule fois, puis le mot de passe est oublié."""
    credentials = request.session.pop(CREDENTIALS_KEY, None)
    if not credentials:
        messages.info(request, "Pour des raisons de sécurité, la fiche d'accès ne s'affiche qu'une fois. "
                               "Générez un nouveau mot de passe si besoin.")
        return redirect("accounts:user_list")
    return render(request, "accounts/user_credentials.html", {
        "c": credentials,
        "login_url": request.build_absolute_uri(reverse("accounts:login")),
    })


def user_edit_view(request, pk):
    user = get_object_or_404(User, pk=pk)
    initial = {"role": role_of(user) or PLANNER, "vehicles": Vehicle.objects.filter(driver=user)}
    form = UserEditForm(request.POST or None, instance=user, initial=initial)
    if request.method == "POST" and form.is_valid():
        if user == request.user and (form.cleaned_data["role"] != ADMIN or not form.cleaned_data["is_active"]):
            messages.error(request, "Vous ne pouvez pas retirer vos propres droits d'administrateur ni désactiver votre compte.")
            return redirect("accounts:user_edit", pk=user.pk)
        user, generated = form.save()
        set_role(user, form.cleaned_data["role"])
        form.save_vehicles(user)
        if generated:
            _remember_credentials(request, user, form.cleaned_data["role"], generated)
            return redirect("accounts:user_credentials")
        messages.success(request, f"Compte « {user.username} » mis à jour.")
        return redirect("accounts:user_list")
    return render(
        request,
        "accounts/user_form.html",
        {"form": form, "title": f"Modifier {user.get_full_name() or user.username}", "descriptions": DESCRIPTIONS,
         "edited": user},
    )
