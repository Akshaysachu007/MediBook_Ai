from django.apps import AppConfig


class DoctorsConfig(AppConfig):
    """Configuration for the doctors application."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.doctors"
    verbose_name = "Doctors"
