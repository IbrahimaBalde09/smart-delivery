from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("connexion/", views.LoginView.as_view(), name="login"),
    path("deconnexion/", views.LogoutView.as_view(), name="logout"),
    path("mot-de-passe/", views.PasswordChangeView.as_view(), name="password_change"),
    path("mot-de-passe/ok/", views.PasswordChangeDoneView.as_view(), name="password_change_done"),
    path("mes-tournees/", views.my_routes_view, name="my_routes"),
    path("utilisateurs/", views.user_list_view, name="user_list"),
    path("utilisateurs/nouveau/", views.user_create_view, name="user_create"),
    path("utilisateurs/fiche-acces/", views.user_credentials_view, name="user_credentials"),
    path("utilisateurs/<int:pk>/", views.user_edit_view, name="user_edit"),
]
