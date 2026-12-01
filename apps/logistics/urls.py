from django.urls import path

from . import views

app_name = "logistics"

urlpatterns = [
    path("", views.dashboard_view, name="dashboard"),

    path("depots/", views.depot_list_view, name="depot_list"),
    path("depots/create/", views.depot_create_view, name="depot_create"),

    path("vehicles/", views.vehicle_list_view, name="vehicle_list"),
    path("vehicles/create/", views.vehicle_create_view, name="vehicle_create"),

    path("orders/", views.order_list_view, name="order_list"),
    path("orders/create/", views.order_create_view, name="order_create"),
    path("orders/import/", views.order_import_view, name="order_import"),
    path("orders/<int:pk>/", views.order_detail_view, name="order_detail"),
]