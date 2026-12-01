from django.contrib import admin
from django.urls import path, include

from apps.routing.views import dashboard_view

urlpatterns = [
    path('admin/', admin.site.urls),

    # Dashboard principal
    path('', dashboard_view, name='dashboard'),

    # Apps
    path('routing/', include('apps.routing.urls')),
    path('logistics/', include('apps.logistics.urls')),
]