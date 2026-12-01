from django.urls import path

from . import views

app_name = "tracking"

urlpatterns = [
    path("chauffeur/tournee/<int:route_id>/", views.driver_route_view, name="driver_route"),
    path("chauffeur/tournee/<int:route_id>/action/", views.route_action_view, name="route_action"),
    path("chauffeur/arret/<int:stop_id>/action/", views.stop_action_view, name="stop_action"),
    path("suivi/", views.live_view, name="live"),
    path("suivi/donnees/", views.live_data_view, name="live_data"),
    path("preuve/<int:stop_id>/<str:kind>/", views.proof_view, name="proof"),
]
