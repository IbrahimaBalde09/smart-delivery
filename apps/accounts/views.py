from datetime import date, time, timedelta

from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.models import User
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme

from apps.logistics.models import Vehicle
from apps.routing.models import OptimizationJob, Route

from .forms import LockoutAuthenticationForm, UserCreateForm, UserEditForm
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
    rows = [{"user": u, "role": role_of(u) if u.is_active else None, "vehicles": list(u.vehicles.all())} for u in users]
    counts = {role: sum(1 for r in rows if r["role"] == role) for role in (ADMIN, PLANNER, DRIVER)}
    return render(
        request,
        "accounts/user_list.html",
        {"rows": rows, "labels": LABELS, "descriptions": DESCRIPTIONS, "counts": counts},
    )


def user_create_view(request):
    form = UserCreateForm(request.POST or None, initial={"role": PLANNER})
    if request.method == "POST" and form.is_valid():
        user = form.save()
        set_role(user, form.cleaned_data["role"])
        form.save_vehicles(user)
        messages.success(request, f"Compte « {user.username} » créé ({LABELS[form.cleaned_data['role']].lower()}).")
        return redirect("accounts:user_list")
    return render(request, "accounts/user_form.html", {"form": form, "title": "Nouvel utilisateur", "descriptions": DESCRIPTIONS})


def user_edit_view(request, pk):
    user = get_object_or_404(User, pk=pk)
    initial = {"role": role_of(user) or PLANNER, "vehicles": Vehicle.objects.filter(driver=user)}
    form = UserEditForm(request.POST or None, instance=user, initial=initial)
    if request.method == "POST" and form.is_valid():
        if user == request.user and (form.cleaned_data["role"] != ADMIN or not form.cleaned_data["is_active"]):
            messages.error(request, "Vous ne pouvez pas retirer vos propres droits d'administrateur ni désactiver votre compte.")
            return redirect("accounts:user_edit", pk=user.pk)
        user = form.save()
        set_role(user, form.cleaned_data["role"])
        form.save_vehicles(user)
        messages.success(request, f"Compte « {user.username} » mis à jour.")
        return redirect("accounts:user_list")
    return render(
        request,
        "accounts/user_form.html",
        {"form": form, "title": f"Modifier {user.get_full_name() or user.username}", "descriptions": DESCRIPTIONS,
         "edited": user},
    )
