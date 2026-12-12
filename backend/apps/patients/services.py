"""Query and business services for patients."""

from django.db.models import QuerySet

from .models import PatientProfile


def get_patient_profiles_queryset() -> QuerySet[PatientProfile]:
    """Return PatientProfile queryset with related User preloaded to prevent N+1 queries."""
    return PatientProfile.objects.select_related("user").order_by("-created_at")
