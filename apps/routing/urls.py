from django.urls import path

from . import views

app_name = "routing"

urlpatterns = [
    path("jobs/", views.optimization_job_list_view, name="optimization_job_list"),
    path("jobs/create/", views.optimization_job_create_view, name="optimization_job_create"),
    path("jobs/<int:pk>/", views.optimization_job_detail_view, name="optimization_job_detail"),

    path("jobs/<int:pk>/export/", views.optimization_job_export_csv_view, name="optimization_job_export_csv"),
    path("jobs/<int:pk>/reset-orders/", views.optimization_job_reset_orders_view, name="optimization_job_reset_orders"),
    path("jobs/<int:pk>/rerun/", views.optimization_job_rerun_view, name="optimization_job_rerun"),

    path("jobs/<int:pk>/simulation/", views.optimization_job_simulation_view, name="optimization_job_simulation"),

    path("multi-depot/", views.multi_depot_optimization_view, name="multi_depot_optimization"),

    path("prediction/", views.demand_prediction_view, name="demand_prediction"),

    path("api/jobs/", views.api_jobs_list, name="api_jobs_list"),
    path("api/jobs/<int:pk>/", views.api_job_detail, name="api_job_detail"),
]