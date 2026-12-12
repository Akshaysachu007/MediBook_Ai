"""Appointment API views for patients and administrators."""

from uuid import UUID

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from common.permissions import IsAdmin, IsOwner, IsPatient

from .models import Appointment
from .serializers import (
    AdminAppointmentCreateSerializer,
    AdminAppointmentUpdateSerializer,
    AppointmentCancelSerializer,
    AppointmentSerializer,
    PatientAppointmentCreateSerializer,
)
from .services import (
    cancel_appointment,
    complete_appointment,
    create_admin_appointment,
    create_patient_appointment,
    update_admin_appointment,
)


def _apply_appointment_filters(qs, params):
    """Apply optional date, status, doctor, and patient filters."""
    appointment_date = params.get("appointment_date")
    if appointment_date:
        qs = qs.filter(appointment_date=appointment_date)

    appt_status = params.get("status")
    if appt_status:
        qs = qs.filter(status=appt_status)

    doctor_id = params.get("doctor")
    if doctor_id:
        qs = qs.filter(doctor_id=doctor_id)

    patient_id = params.get("patient")
    if patient_id:
        qs = qs.filter(patient_id=patient_id)

    return qs


class PatientAppointmentCreateView(APIView):
    """Book an appointment as the authenticated patient."""

    permission_classes = [IsAuthenticated, IsPatient]

    @extend_schema(
        request=PatientAppointmentCreateSerializer,
        responses={201: AppointmentSerializer},
        tags=["Appointments"],
        summary="Book an appointment (Patient)",
    )
    def post(self, request: Request) -> Response:
        serializer = PatientAppointmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        appointment = create_patient_appointment(
            actor=request.user,
            doctor_id=data["doctor"],
            appointment_date=data["appointment_date"],
            start_time=data["start_time"],
            end_time=data["end_time"],
            payment_method=data["payment_method"],
            booking_source=data["booking_source"],
            patient_note=data["patient_note"],
        )
        appointment = Appointment.objects.select_related("doctor", "patient").get(pk=appointment.pk)
        return Response(AppointmentSerializer(appointment).data, status=status.HTTP_201_CREATED)


class MyAppointmentListView(generics.ListAPIView):
    """Paginated list of the authenticated patient's own appointments."""

    serializer_class = AppointmentSerializer
    permission_classes = [IsAuthenticated, IsPatient]

    def get_queryset(self):
        qs = (
            Appointment.objects.select_related("doctor", "patient")
            .filter(patient=self.request.user)
            .order_by("-appointment_date", "start_time")
        )
        return _apply_appointment_filters(qs, self.request.query_params)

    @extend_schema(
        parameters=[
            OpenApiParameter("appointment_date", str, required=False),
            OpenApiParameter("status", str, required=False),
            OpenApiParameter("doctor", str, required=False),
        ],
        tags=["Appointments"],
        summary="List my appointments (Patient)",
    )
    def get(self, request: Request, *args, **kwargs) -> Response:
        return super().get(request, *args, **kwargs)


class AppointmentDetailView(generics.RetrieveAPIView):
    """Retrieve appointment details (Admin or owning Patient)."""

    serializer_class = AppointmentSerializer
    permission_classes = [IsAuthenticated, IsAdmin | IsOwner]
    lookup_field = "id"

    def get_queryset(self):
        return Appointment.objects.select_related("doctor", "patient")

    @extend_schema(
        tags=["Appointments"],
        summary="Retrieve appointment details",
    )
    def get(self, request: Request, *args, **kwargs) -> Response:
        return super().get(request, *args, **kwargs)


class AppointmentCancelView(APIView):
    """Cancel a BOOKED appointment (Admin or owning Patient)."""

    permission_classes = [IsAuthenticated, IsAdmin | IsOwner]

    @extend_schema(
        request=AppointmentCancelSerializer,
        responses={200: AppointmentSerializer},
        tags=["Appointments"],
        summary="Cancel an appointment",
    )
    def post(self, request: Request, id: UUID) -> Response:
        appointment_obj = get_object_or_404(
            Appointment.objects.select_related("doctor", "patient"), pk=id
        )
        self.check_object_permissions(request, appointment_obj)

        serializer = AppointmentCancelSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        cancelled = cancel_appointment(
            appointment_id=id,
            actor=request.user,
            reason=serializer.validated_data["cancellation_reason"],
        )
        return Response(AppointmentSerializer(cancelled).data, status=status.HTTP_200_OK)


class AdminAppointmentListCreateView(generics.ListCreateAPIView):
    """List clinic appointments or create an appointment on behalf of a patient (Admin only)."""

    permission_classes = [IsAuthenticated, IsAdmin]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return AdminAppointmentCreateSerializer
        return AppointmentSerializer

    def get_queryset(self):
        qs = Appointment.objects.select_related("doctor", "patient").order_by(
            "-appointment_date", "start_time"
        )
        return _apply_appointment_filters(qs, self.request.query_params)

    @extend_schema(
        parameters=[
            OpenApiParameter("appointment_date", str, required=False),
            OpenApiParameter("status", str, required=False),
            OpenApiParameter("doctor", str, required=False),
            OpenApiParameter("patient", str, required=False),
        ],
        tags=["Admin Appointments"],
        summary="List all clinic appointments (Admin)",
    )
    def get(self, request: Request, *args, **kwargs) -> Response:
        return super().get(request, *args, **kwargs)

    @extend_schema(
        request=AdminAppointmentCreateSerializer,
        responses={201: AppointmentSerializer},
        tags=["Admin Appointments"],
        summary="Create an appointment for a patient (Admin)",
    )
    def post(self, request: Request, *args, **kwargs) -> Response:
        serializer = AdminAppointmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        appointment = create_admin_appointment(
            actor=request.user,
            patient_id=data["patient"],
            doctor_id=data["doctor"],
            appointment_date=data["appointment_date"],
            start_time=data["start_time"],
            end_time=data["end_time"],
            booking_source=data["booking_source"],
            patient_note=data["patient_note"],
        )
        appointment = Appointment.objects.select_related("doctor", "patient").get(pk=appointment.pk)
        return Response(AppointmentSerializer(appointment).data, status=status.HTTP_201_CREATED)


class AdminAppointmentUpdateView(APIView):
    """Update permitted admin fields on an appointment (Admin only)."""

    permission_classes = [IsAuthenticated, IsAdmin]

    @extend_schema(
        request=AdminAppointmentUpdateSerializer,
        responses={200: AppointmentSerializer},
        tags=["Admin Appointments"],
        summary="Update appointment administrative fields (Admin)",
    )
    def patch(self, request: Request, id: UUID) -> Response:
        appointment = get_object_or_404(
            Appointment.objects.select_related("doctor", "patient"), pk=id
        )
        serializer = AdminAppointmentUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = update_admin_appointment(
            appointment=appointment,
            data=serializer.validated_data,
        )
        return Response(AppointmentSerializer(updated).data, status=status.HTTP_200_OK)


class AdminAppointmentCompleteView(APIView):
    """Mark a BOOKED appointment as COMPLETED (Admin only)."""

    permission_classes = [IsAuthenticated, IsAdmin]

    @extend_schema(
        request=None,
        responses={200: AppointmentSerializer},
        tags=["Admin Appointments"],
        summary="Complete an appointment (Admin)",
    )
    def post(self, request: Request, id: UUID) -> Response:
        completed = complete_appointment(appointment_id=id, actor=request.user)
        return Response(AppointmentSerializer(completed).data, status=status.HTTP_200_OK)
