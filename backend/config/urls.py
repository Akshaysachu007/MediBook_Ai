"""Root URL configuration for MediBook AI."""

from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)

from apps.doctors.urls import doctor_urlpatterns, schedule_urlpatterns
from common.views import HealthCheckView

api_v1_patterns = [
    path("health/", HealthCheckView.as_view(), name="health-check"),
    path("auth/", include("apps.accounts.urls")),
    path("patients/", include("apps.patients.urls")),
    path("doctors/", include((doctor_urlpatterns, "doctors"))),
    path("schedules/", include((schedule_urlpatterns, "schedules"))),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
]

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include(api_v1_patterns)),
]
