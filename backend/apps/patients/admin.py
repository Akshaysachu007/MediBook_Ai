"""Django Admin configuration for patients."""

from django.contrib import admin

from .models import PatientProfile


@admin.register(PatientProfile)
class PatientProfileAdmin(admin.ModelAdmin):
    """Admin configuration for PatientProfile."""

    list_display = ("user", "date_of_birth", "gender", "created_at")
    list_filter = ("gender",)
    list_select_related = ("user",)
    search_fields = ("user__email", "user__first_name", "user__last_name")
    readonly_fields = ("id", "created_at", "updated_at")
    raw_id_fields = ("user",)
