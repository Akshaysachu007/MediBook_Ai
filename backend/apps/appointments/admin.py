"""Django Admin configuration for appointments and slot reservations."""

from django.contrib import admin

from .models import Appointment, SlotReservation


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    """Admin configuration for Appointment records."""

    list_display = (
        "id",
        "doctor",
        "patient",
        "appointment_date",
        "start_time",
        "end_time",
        "status",
        "payment_method",
        "payment_status",
        "consultation_fee_snapshot",
    )
    list_filter = (
        "status",
        "payment_method",
        "payment_status",
        "booking_source",
        "appointment_date",
    )
    list_select_related = ("doctor", "patient", "created_by")
    search_fields = (
        "doctor__full_name",
        "patient__email",
        "patient__first_name",
        "patient__last_name",
    )
    readonly_fields = (
        "id",
        "consultation_fee_snapshot",
        "cancelled_at",
        "created_at",
        "updated_at",
    )
    raw_id_fields = ("doctor", "patient", "created_by")


@admin.register(SlotReservation)
class SlotReservationAdmin(admin.ModelAdmin):
    """Admin configuration for SlotReservation records."""

    list_display = (
        "id",
        "doctor",
        "patient",
        "appointment_date",
        "start_time",
        "end_time",
        "status",
        "expires_at",
    )
    list_filter = ("status", "appointment_date")
    list_select_related = ("doctor", "patient")
    search_fields = ("doctor__full_name", "patient__email")
    readonly_fields = ("id", "created_at", "updated_at")
    raw_id_fields = ("doctor", "patient")
