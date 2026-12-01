from django.contrib import admin
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.routing import api
from apps.routing.views import dashboard_view

router = DefaultRouter()
router.register("depots", api.DepotViewSet)
router.register("vehicles", api.VehicleViewSet)
router.register("orders", api.OrderViewSet, basename="order")
router.register("jobs", api.JobViewSet)

urlpatterns = [
    path("", dashboard_view, name="dashboard"),
    path("", include("apps.accounts.urls")),
    path("assistant/", include("apps.assistant.urls")),
    path("", include("apps.tracking.urls")),
    path("logistics/", include("apps.logistics.urls")),
    path("routing/", include("apps.routing.urls")),
    path("api/forecast/", api.forecast_api, name="api_forecast"),
    path("api/ai/models/", api.ai_models_api, name="api_ai_models"),
    path("api/ai/anticipation/", api.anticipation_api, name="api_anticipation"),
    path("api/", include(router.urls)),
    path("admin/", admin.site.urls),
]
