"""Patient API views."""

from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.permissions import IsAuthenticated

from common.permissions import IsAdmin, IsOwner

from .serializers import PatientRecordSerializer
from .services import get_patient_profiles_queryset


class PatientListView(generics.ListAPIView):
    """Paginated list of all patient profiles (ADMIN only)."""

    serializer_class = PatientRecordSerializer
    permission_classes = [IsAuthenticated, IsAdmin]

    def get_queryset(self):
        return get_patient_profiles_queryset()

    @extend_schema(
        tags=["Patients"],
        summary="List all patients (Admin only)",
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class PatientDetailView(generics.RetrieveAPIView):
    """Retrieve a single patient profile (Admin or owning Patient)."""

    serializer_class = PatientRecordSerializer
    permission_classes = [IsAuthenticated, IsAdmin | IsOwner]
    lookup_field = "id"

    def get_queryset(self):
        return get_patient_profiles_queryset()

    @extend_schema(
        tags=["Patients"],
        summary="Retrieve a patient profile",
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)
