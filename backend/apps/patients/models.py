"""PatientProfile model for MediBook AI."""

import uuid

from django.conf import settings
from django.db import models


class PatientProfile(models.Model):
    """
    Extended profile for PATIENT users.

    Admin users do not require a PatientProfile.
    """

    class Gender(models.TextChoices):
        MALE = "MALE", "Male"
        FEMALE = "FEMALE", "Female"
        OTHER = "OTHER", "Other"
        PREFER_NOT_TO_SAY = "PREFER_NOT_TO_SAY", "Prefer not to say"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="patient_profile",
    )
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(
        max_length=20,
        choices=Gender.choices,
        blank=True,
        default="",
    )
    address = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "patients_patient_profile"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(gender__in=["", "MALE", "FEMALE", "OTHER", "PREFER_NOT_TO_SAY"]),
                name="chk_patient_valid_gender",
            ),
        ]

    def __str__(self) -> str:
        return f"PatientProfile({self.user_id})"
