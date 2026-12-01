from django.urls import path

from . import views

app_name = "routing"

urlpatterns = [
    path("jobs/", views.optimization_job_list_view, name="optimization_job_list"),
    path("jobs/new/", views.optimization_job_create_view, name="optimization_job_create"),
    path("jobs/<int:pk>/", views.optimization_job_detail_view, name="optimization_job_detail"),
    path("jobs/<int:pk>/status/", views.optimization_job_status_view, name="optimization_job_status"),
    path("jobs/<int:pk>/risk/", views.optimization_job_risk_view, name="optimization_job_risk"),
    path("jobs/<int:pk>/export/", views.optimization_job_export_csv_view, name="optimization_job_export_csv"),
    path("jobs/<int:pk>/reset-orders/", views.optimization_job_reset_orders_view, name="optimization_job_reset_orders"),
    path("jobs/<int:pk>/rerun/", views.optimization_job_rerun_view, name="optimization_job_rerun"),
    path("jobs/<int:pk>/delete/", views.optimization_job_delete_view, name="optimization_job_delete"),
    path("jobs/<int:pk>/routes/<int:number>/sheet/", views.route_sheet_view, name="route_sheet"),
    path("multi-depot/", views.multi_depot_optimization_view, name="multi_depot_optimization"),
    path("prediction/", views.demand_prediction_view, name="demand_prediction"),
    path("ai/", views.ai_center_view, name="ai_center"),
    path("ai/guide/", views.ai_guide_view, name="ai_guide"),
    path("ai/retrain/", views.ai_retrain_view, name="ai_retrain"),
    path("ai/anticipation/", views.anticipation_view, name="anticipation"),
]
