import os
from datetime import date

from django.conf import settings

from apps.logistics.models import Order

from .models import OptimizationJob


def _asset_version() -> str:
    """Version des fichiers CSS/JS (date de modification) : force le navigateur à recharger après une mise à jour."""
    stamps = []
    for name in ("css/styles.css", "js/app.js", "js/assistant.js", "js/driver.js"):
        try:
            stamps.append(int(os.path.getmtime(settings.BASE_DIR / "static" / name)))
        except OSError:
            pass
    return str(max(stamps, default=0))


def navigation(request):
    """Compteurs affichés dans la barre latérale."""
    from apps.accounts.roles import ADMIN, DRIVER, LABELS, PLANNER

    role = getattr(request, "role", None)
    match = getattr(request, "resolver_match", None)
    tiles = {
        "nav_section": f"{match.namespace}:{match.url_name}" if match and match.namespace else (match.url_name if match else ""),
        "map_tile_providers": settings.MAP_TILE_PROVIDERS,
        "asset_version": _asset_version(),
        "current_role": role,
        "role_label": LABELS.get(role, ""),
        "is_admin": role == ADMIN,
        "is_planner": role in (ADMIN, PLANNER),
        "is_driver": role == DRIVER,
    }
    if role == DRIVER or role is None:
        return tiles
    if request.path.startswith(("/admin", "/api", "/static")):
        return tiles
    return {
        **tiles,
        "nav_pending_today": Order.objects.filter(delivery_date=date.today(), status=Order.Status.PENDING).count(),
        "nav_running_jobs": OptimizationJob.objects.filter(status__in=["pending", "running"]).count(),
    }
