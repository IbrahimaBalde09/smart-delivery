from django.urls import path

from . import views

app_name = "logistics"

urlpatterns = [
    path("depots/", views.depot_list_view, name="depot_list"),
    path("depots/new/", views.depot_form_view, name="depot_create"),
    path("depots/<int:pk>/edit/", views.depot_form_view, name="depot_edit"),

    path("vehicles/", views.vehicle_list_view, name="vehicle_list"),
    path("vehicles/new/", views.vehicle_form_view, name="vehicle_create"),
    path("vehicles/<int:pk>/edit/", views.vehicle_form_view, name="vehicle_edit"),
    path("vehicles/<int:pk>/toggle/", views.vehicle_toggle_view, name="vehicle_toggle"),

    path("orders/", views.order_list_view, name="order_list"),
    path("orders/new/", views.order_form_view, name="order_create"),
    path("orders/import/", views.order_import_view, name="order_import"),
    path("orders/<int:pk>/", views.order_detail_view, name="order_detail"),
    path("orders/<int:pk>/edit/", views.order_form_view, name="order_edit"),
]
