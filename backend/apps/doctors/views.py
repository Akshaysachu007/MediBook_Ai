"""API views for doctors, weekly schedules, and availability."""

from uuid import UUID

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from common.permissions import IsAdmin

from .models import Doctor, DoctorSchedule
from .serializers import (
    DoctorAvailabilitySerializer,
    DoctorScheduleSerializer,
    DoctorScheduleWriteSerializer,
    DoctorSerializer,
    DoctorWriteSerializer,
)
from .services import (
    create_doctor,
    create_schedule,
    deactivate_doctor,
    deactivate_schedule,
    get_doctor_availability,
    get_doctor_schedules_queryset,
    get_doctors_queryset,
    update_doctor,
    update_schedule,
)


def _is_admin_user(request: Request) -> bool:
    """Return True if the request belongs to an authenticated ADMIN user."""
    user = request.user
    return bool(user and user.is_authenticated and getattr(user, "role", None) == "ADMIN")


def _parse_optional_bool(raw: str | None) -> bool | None:
    """Parse optional query param boolean ('true'/'false')."""
    if raw is None:
        return None
    lowered = raw.strip().lower()
    if lowered in ("true", "1"):
        return True
    if lowered in ("false", "0"):
        return False
    return None


class DoctorListCreateView(generics.ListCreateAPIView):
    """List doctors (public: active only; admin: all) or create a doctor (admin)."""

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated(), IsAdmin()]
        return [AllowAny()]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return DoctorWriteSerializer
        return DoctorSerializer

    def get_queryset(self):
        is_admin = _is_admin_user(self.request)
        specialization = self.request.query_params.get("specialization")
        search = self.request.query_params.get("search")
        is_active = _parse_optional_bool(self.request.query_params.get("is_active"))
        return get_doctors_queryset(
            include_inactive=is_admin,
            specialization=specialization,
            is_active=is_active if is_admin else None,
            search=search,
        )

    @extend_schema(
        parameters=[
            OpenApiParameter("specialization", str, required=False),
            OpenApiParameter("search", str, required=False),
            OpenApiParameter("is_active", bool, required=False, description="Admin only"),
        ],
        responses={200: DoctorSerializer(many=True)},
        tags=["Doctors"],
        summary="List doctors",
    )
    def get(self, request: Request, *args, **kwargs) -> Response:
        return super().get(request, *args, **kwargs)

    @extend_schema(
        request=DoctorWriteSerializer,
        responses={201: DoctorSerializer},
        tags=["Doctors"],
        summary="Create a doctor (Admin only)",
    )
    def post(self, request: Request, *args, **kwargs) -> Response:
        serializer = DoctorWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        doctor = create_doctor(**serializer.validated_data)
        return Response(DoctorSerializer(doctor).data, status=status.HTTP_201_CREATED)


class DoctorDetailView(APIView):
    """Retrieve, update, or soft-deactivate a doctor."""

    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated(), IsAdmin()]

    def _get_doctor(self, request: Request, id: UUID) -> Doctor:
        if _is_admin_user(request):
            return get_object_or_404(Doctor, pk=id)
        return get_object_or_404(Doctor, pk=id, is_active=True)

    @extend_schema(
        responses={200: DoctorSerializer},
        tags=["Doctors"],
        summary="Retrieve doctor details",
    )
    def get(self, request: Request, id: UUID) -> Response:
        doctor = self._get_doctor(request, id)
        return Response(DoctorSerializer(doctor).data, status=status.HTTP_200_OK)

    @extend_schema(
        request=DoctorWriteSerializer,
        responses={200: DoctorSerializer},
        tags=["Doctors"],
        summary="Update a doctor (Admin only)",
    )
    def patch(self, request: Request, id: UUID) -> Response:
        doctor = get_object_or_404(Doctor, pk=id)
        serializer = DoctorWriteSerializer(doctor, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = update_doctor(doctor=doctor, **serializer.validated_data)
        return Response(DoctorSerializer(updated).data, status=status.HTTP_200_OK)

    @extend_schema(
        responses={200: OpenApiResponse(description="Doctor deactivated successfully")},
        tags=["Doctors"],
        summary="Deactivate a doctor (Admin only)",
    )
    def delete(self, request: Request, id: UUID) -> Response:
        doctor = get_object_or_404(Doctor, pk=id)
        deactivate_doctor(doctor=doctor)
        return Response({"detail": "Doctor deactivated successfully."}, status=status.HTTP_200_OK)


class DoctorScheduleListCreateView(APIView):
    """List a doctor's weekly schedules or create a new schedule for that doctor."""

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated(), IsAdmin()]
        return [AllowAny()]

    @extend_schema(
        responses={200: DoctorScheduleSerializer(many=True)},
        tags=["Schedules"],
        summary="List schedules for a doctor",
    )
    def get(self, request: Request, id: UUID) -> Response:
        is_admin = _is_admin_user(request)
        if is_admin:
            doctor = get_object_or_404(Doctor, pk=id)
        else:
            doctor = get_object_or_404(Doctor, pk=id, is_active=True)

        raw_weekday = request.query_params.get("weekday")
        weekday = int(raw_weekday) if raw_weekday is not None and raw_weekday.isdigit() else None
        is_active = _parse_optional_bool(request.query_params.get("is_active"))

        schedules = get_doctor_schedules_queryset(
            doctor=doctor,
            include_inactive=is_admin,
            weekday=weekday,
            is_active=is_active if is_admin else None,
        )
        return Response(
            DoctorScheduleSerializer(schedules, many=True).data, status=status.HTTP_200_OK
        )

    @extend_schema(
        request=DoctorScheduleWriteSerializer,
        responses={201: DoctorScheduleSerializer},
        tags=["Schedules"],
        summary="Create a schedule for a doctor (Admin only)",
    )
    def post(self, request: Request, id: UUID) -> Response:
        serializer = DoctorScheduleWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        schedule = create_schedule(doctor_id=id, **serializer.validated_data)
        return Response(DoctorScheduleSerializer(schedule).data, status=status.HTTP_201_CREATED)


class ScheduleDetailView(APIView):
    """Update or soft-deactivate an existing schedule (Admin only)."""

    permission_classes = [IsAuthenticated, IsAdmin]

    @extend_schema(
        request=DoctorScheduleWriteSerializer,
        responses={200: DoctorScheduleSerializer},
        tags=["Schedules"],
        summary="Update a schedule (Admin only)",
    )
    def patch(self, request: Request, id: UUID) -> Response:
        schedule = get_object_or_404(DoctorSchedule.objects.select_related("doctor"), pk=id)
        serializer = DoctorScheduleWriteSerializer(schedule, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = update_schedule(schedule=schedule, **serializer.validated_data)
        return Response(DoctorScheduleSerializer(updated).data, status=status.HTTP_200_OK)

    @extend_schema(
        responses={200: OpenApiResponse(description="Schedule deactivated successfully")},
        tags=["Schedules"],
        summary="Deactivate a schedule (Admin only)",
    )
    def delete(self, request: Request, id: UUID) -> Response:
        schedule = get_object_or_404(DoctorSchedule, pk=id)
        deactivate_schedule(schedule=schedule)
        return Response(
            {"detail": "Schedule deactivated successfully."},
            status=status.HTTP_200_OK,
        )


class DoctorAvailabilityView(APIView):
    """Return schedule-derived candidate appointment slots for a doctor on a given date."""

    permission_classes = [AllowAny]

    @extend_schema(
        parameters=[
            OpenApiParameter("date", str, required=True, description="Target date (YYYY-MM-DD)"),
        ],
        responses={200: DoctorAvailabilitySerializer},
        tags=["Doctors"],
        summary="Get doctor availability candidate slots for a date",
    )
    def get(self, request: Request, id: UUID) -> Response:
        data = get_doctor_availability(
            doctor_id=id,
            date_str=request.query_params.get("date"),
        )
        return Response(data, status=status.HTTP_200_OK)
