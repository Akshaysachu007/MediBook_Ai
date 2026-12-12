"""Django Admin configuration for doctors and schedules."""

from django.contrib import admin

from .models import Doctor, DoctorSchedule


@admin.register(Doctor)
class DoctorAdmin(admin.ModelAdmin):
    """Admin configuration for Doctor records."""

    list_display = (
        "full_name",
        "specialization",
        "qualification",
        "experience_years",
        "consultation_fee",
        "is_active",
        "created_at",
    )
    list_filter = ("is_active", "specialization")
    search_fields = ("full_name", "specialization", "qualification")
    readonly_fields = ("id", "created_at", "updated_at")
    ordering = ("full_name",)


@admin.register(DoctorSchedule)
class DoctorScheduleAdmin(admin.ModelAdmin):
    """Admin configuration for DoctorSchedule records."""

    list_display = (
        "doctor",
        "weekday",
        "start_time",
        "end_time",
        "slot_duration_minutes",
        "break_start",
        "break_end",
        "is_active",
    )
    list_filter = ("weekday", "is_active", "doctor__specialization")
    list_select_related = ("doctor",)
    search_fields = ("doctor__full_name", "doctor__specialization")
    readonly_fields = ("id", "created_at", "updated_at")
    raw_id_fields = ("doctor",)
