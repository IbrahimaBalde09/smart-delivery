from django.urls import path

from . import views

app_name = "assistant"

urlpatterns = [
    path("ask/", views.ask_view, name="ask"),
    path("suggestions/", views.suggestions_view, name="suggestions"),
]
