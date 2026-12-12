"""Doctor and DoctorSchedule models for MediBook AI."""

import uuid
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Doctor(models.Model):
    """
    Clinic doctor record (database-only; no login account or dashboard).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    full_name = models.CharField(max_length=200)
    specialization = models.CharField(max_length=150)
    qualification = models.CharField(max_length=250)
    experience_years = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(80)],
    )
    bio = models.TextField(blank=True, default="")
    consultation_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    profile_image = models.URLField(max_length=500, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "doctors_doctor"
        ordering = ["full_name", "-created_at"]
        indexes = [
            models.Index(fields=["is_active", "specialization"], name="idx_doctor_active_spec"),
            models.Index(fields=["is_active", "full_name"], name="idx_doctor_active_name"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(experience_years__gte=0),
                name="chk_doctor_exp_non_neg",
            ),
            models.CheckConstraint(
                condition=models.Q(consultation_fee__gte=Decimal("0.00")),
                name="chk_doctor_fee_non_neg",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.full_name} ({self.specialization})"


class DoctorSchedule(models.Model):
    """
    Weekly working schedule for a doctor.

    Weekday values match Python's date.weekday() convention (0=Monday .. 6=Sunday).
    """

    class Weekday(models.IntegerChoices):
        MONDAY = 0, "Monday"
        TUESDAY = 1, "Tuesday"
        WEDNESDAY = 2, "Wednesday"
        THURSDAY = 3, "Thursday"
        FRIDAY = 4, "Friday"
        SATURDAY = 5, "Saturday"
        SUNDAY = 6, "Sunday"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    doctor = models.ForeignKey(
        Doctor,
        on_delete=models.CASCADE,
        related_name="schedules",
    )
    weekday = models.PositiveSmallIntegerField(choices=Weekday.choices)
    start_time = models.TimeField()
    end_time = models.TimeField()
    slot_duration_minutes = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(480)],
    )
    break_start = models.TimeField(null=True, blank=True)
    break_end = models.TimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "doctors_schedule"
        ordering = ["weekday", "start_time"]
        indexes = [
            models.Index(
                fields=["doctor", "weekday", "is_active"],
                name="idx_sched_doc_day_active",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(weekday__gte=0, weekday__lte=6),
                name="chk_sched_valid_weekday",
            ),
            models.CheckConstraint(
                condition=models.Q(end_time__gt=models.F("start_time")),
                name="chk_sched_end_after_start",
            ),
            models.CheckConstraint(
                condition=models.Q(slot_duration_minutes__gt=0),
                name="chk_sched_pos_duration",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(break_start__isnull=True, break_end__isnull=True)
                    | models.Q(
                        break_start__isnull=False,
                        break_end__isnull=False,
                        break_end__gt=models.F("break_start"),
                        break_start__gte=models.F("start_time"),
                        break_end__lte=models.F("end_time"),
                    )
                ),
                name="chk_sched_valid_break",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.doctor.full_name} - {self.get_weekday_display()} ({self.start_time}-{self.end_time})"

    def clean(self) -> None:
        """Enforce schedule time, break, doctor-active, and overlap invariants."""
        super().clean()
        errors: dict[str, list[str]] = {}

        if self.start_time and self.end_time and self.end_time <= self.start_time:
            errors.setdefault("end_time", []).append("End time must be after start time.")

        if self.slot_duration_minutes is not None and self.slot_duration_minutes <= 0:
            errors.setdefault("slot_duration_minutes", []).append(
                "Slot duration must be a positive number of minutes."
            )

        has_break_start = self.break_start is not None
        has_break_end = self.break_end is not None
        if has_break_start != has_break_end:
            errors.setdefault("break_start", []).append(
                "Both break_start and break_end must be provided together."
            )
        elif has_break_start and has_break_end:
            if self.break_end <= self.break_start:
                errors.setdefault("break_end", []).append("Break end must be after break start.")
            if self.start_time and self.break_start < self.start_time:
                errors.setdefault("break_start", []).append(
                    "Break start must be within working hours."
                )
            if self.end_time and self.break_end > self.end_time:
                errors.setdefault("break_end", []).append("Break end must be within working hours.")

        if self.doctor_id and self.is_active:
            if not self.doctor.is_active:
                errors.setdefault("is_active", []).append(
                    "Inactive doctors cannot have active schedules."
                )

            if self.weekday is not None and self.start_time and self.end_time:
                overlapping = (
                    DoctorSchedule.objects.filter(
                        doctor_id=self.doctor_id,
                        weekday=self.weekday,
                        is_active=True,
                    )
                    .exclude(pk=self.pk)
                    .filter(
                        start_time__lt=self.end_time,
                        end_time__gt=self.start_time,
                    )
                    .exists()
                )
                if overlapping:
                    errors.setdefault("non_field_errors", []).append(
                        "Schedule overlaps with an existing active schedule for this doctor and weekday."
                    )

        if errors:
            raise ValidationError(errors)
