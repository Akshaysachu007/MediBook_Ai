"""Appointment and SlotReservation models for MediBook AI."""

import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class Appointment(models.Model):
    """Clinic appointment linking a PATIENT User and a Doctor."""

    class Status(models.TextChoices):
        BOOKED = "BOOKED", "Booked"
        CANCELLED = "CANCELLED", "Cancelled"
        COMPLETED = "COMPLETED", "Completed"

    class PaymentStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PAID = "PAID", "Paid"
        FAILED = "FAILED", "Failed"
        REFUNDED = "REFUNDED", "Refunded"

    class BookingSource(models.TextChoices):
        PATIENT_MANUAL = "PATIENT_MANUAL", "Patient Manual"
        PATIENT_AI = "PATIENT_AI", "Patient AI"
        ADMIN_MANUAL = "ADMIN_MANUAL", "Admin Manual"
        ADMIN_AI = "ADMIN_AI", "Admin AI"

    class PaymentMethod(models.TextChoices):
        RAZORPAY = "RAZORPAY", "Razorpay"
        PAY_AT_COUNTER = "PAY_AT_COUNTER", "Pay at Counter"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    patient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="appointments",
    )
    doctor = models.ForeignKey(
        "doctors.Doctor",
        on_delete=models.PROTECT,
        related_name="appointments",
    )
    appointment_date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.BOOKED,
    )
    booking_source = models.CharField(
        max_length=20,
        choices=BookingSource.choices,
    )
    payment_method = models.CharField(
        max_length=20,
        choices=PaymentMethod.choices,
    )
    payment_status = models.CharField(
        max_length=16,
        choices=PaymentStatus.choices,
        default=PaymentStatus.PENDING,
    )
    consultation_fee_snapshot = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    patient_note = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_appointments",
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "appointments_appointment"
        ordering = ["-appointment_date", "start_time"]
        indexes = [
            models.Index(fields=["doctor", "appointment_date"], name="idx_appt_doc_date"),
            models.Index(fields=["patient", "appointment_date"], name="idx_appt_pat_date"),
            models.Index(fields=["status"], name="idx_appt_status"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_time__gt=models.F("start_time")),
                name="chk_appt_end_after_start",
            ),
            models.CheckConstraint(
                condition=models.Q(consultation_fee_snapshot__gte=Decimal("0.00")),
                name="chk_appt_fee_non_neg",
            ),
            models.UniqueConstraint(
                fields=["doctor", "appointment_date", "start_time"],
                condition=models.Q(status__in=["BOOKED", "COMPLETED"]),
                name="uq_appt_active_slot",
            ),
        ]

    def __str__(self) -> str:
        return f"Appointment({self.doctor_id}, {self.appointment_date} {self.start_time}, {self.status})"

    def clean(self) -> None:
        super().clean()
        errors: dict[str, list[str]] = {}
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            errors.setdefault("end_time", []).append("End time must be after start time.")
        if self.consultation_fee_snapshot is not None and self.consultation_fee_snapshot < 0:
            errors.setdefault("consultation_fee_snapshot", []).append(
                "Consultation fee snapshot cannot be negative."
            )
        if errors:
            raise ValidationError(errors)


class SlotReservation(models.Model):
    """Temporary slot hold (e.g., during future Razorpay checkout)."""

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        CONVERTED = "CONVERTED", "Converted"
        EXPIRED = "EXPIRED", "Expired"
        RELEASED = "RELEASED", "Released"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    doctor = models.ForeignKey(
        "doctors.Doctor",
        on_delete=models.CASCADE,
        related_name="slot_reservations",
    )
    patient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="slot_reservations",
    )
    appointment_date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    expires_at = models.DateTimeField()
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "appointments_slot_reservation"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["doctor", "appointment_date", "status"],
                name="idx_res_doc_date_status",
            ),
            models.Index(fields=["expires_at"], name="idx_res_expires_at"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_time__gt=models.F("start_time")),
                name="chk_res_end_after_start",
            ),
        ]

    def __str__(self) -> str:
        return f"SlotReservation({self.doctor_id}, {self.appointment_date} {self.start_time}, {self.status})"

    def clean(self) -> None:
        super().clean()
        errors: dict[str, list[str]] = {}
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            errors.setdefault("end_time", []).append("End time must be after start time.")
        if self._state.adding and self.expires_at and self.expires_at <= timezone.now():
            errors.setdefault("expires_at", []).append("Reservation expiry must be in the future.")
        if errors:
            raise ValidationError(errors)
