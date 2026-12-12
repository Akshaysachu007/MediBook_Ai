"""Centralized booking, reservation, cancellation, and completion service layer."""

import logging
from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import (
    APIException,
    NotFound,
    PermissionDenied,
)
from rest_framework.exceptions import (
    ValidationError as DRFValidationError,
)

from apps.accounts.models import User
from apps.doctors.models import Doctor, DoctorSchedule
from apps.doctors.services import generate_schedule_slot_pairs, get_doctor_availability

from .models import Appointment, SlotReservation

logger = logging.getLogger(__name__)

DEFAULT_RESERVATION_MINUTES = 10


class SlotConflictError(APIException):
    """Raised when a requested slot overlaps an existing booking or active reservation."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "This time slot is no longer available."
    default_code = "slot_conflict"


def check_doctor_availability(*, doctor_id: UUID, date_str: str | None) -> dict[str, Any]:
    """Delegate to the single source of truth availability service."""
    return get_doctor_availability(doctor_id=doctor_id, date_str=date_str)


def _lock_active_doctor(doctor_id: UUID) -> Doctor:
    """Acquire a row lock on an active Doctor inside an active transaction."""
    doctor = Doctor.objects.select_for_update().filter(pk=doctor_id).first()
    if doctor is None:
        raise NotFound("Doctor not found.")
    if not doctor.is_active:
        raise DRFValidationError({"doctor": ["Inactive doctors cannot accept bookings."]})
    return doctor


def _validate_booking_date_and_slot(
    *,
    doctor: Doctor,
    appointment_date: date,
    start_time: time,
    end_time: time,
) -> None:
    """Validate date is not in the past and [start_time, end_time) is a valid schedule slot."""
    if appointment_date < timezone.localdate():
        raise DRFValidationError({"appointment_date": ["Cannot book a past date."]})

    if end_time <= start_time:
        raise DRFValidationError({"end_time": ["End time must be after start time."]})

    schedules = DoctorSchedule.objects.filter(
        doctor=doctor,
        weekday=appointment_date.weekday(),
        is_active=True,
    )
    valid_pairs: set[tuple[time, time]] = set()
    for schedule in schedules:
        valid_pairs.update(
            generate_schedule_slot_pairs(schedule=schedule, target_date=appointment_date)
        )

    if (start_time, end_time) not in valid_pairs:
        raise DRFValidationError(
            {"start_time": ["Requested time does not match an available schedule slot."]}
        )


def _ensure_slot_is_free(
    *,
    doctor: Doctor,
    appointment_date: date,
    start_time: time,
    end_time: time,
    exclude_reservation_id: UUID | None = None,
) -> None:
    """Verify no overlapping active/completed appointment or unexpired active reservation exists."""
    appt_conflict = Appointment.objects.filter(
        doctor=doctor,
        appointment_date=appointment_date,
        status__in=[Appointment.Status.BOOKED, Appointment.Status.COMPLETED],
        start_time__lt=end_time,
        end_time__gt=start_time,
    ).exists()
    if appt_conflict:
        raise SlotConflictError("This time slot is already booked.")

    res_qs = SlotReservation.objects.filter(
        doctor=doctor,
        appointment_date=appointment_date,
        status=SlotReservation.Status.ACTIVE,
        expires_at__gt=timezone.now(),
        start_time__lt=end_time,
        end_time__gt=start_time,
    )
    if exclude_reservation_id is not None:
        res_qs = res_qs.exclude(pk=exclude_reservation_id)
    if res_qs.exists():
        raise SlotConflictError("This time slot is currently reserved.")


def _persist_appointment(
    *,
    patient: User,
    doctor: Doctor,
    appointment_date: date,
    start_time: time,
    end_time: time,
    booking_source: str,
    payment_method: str,
    patient_note: str,
    created_by: User,
) -> Appointment:
    """Create and validate Appointment while mapping DB uniqueness conflicts to 409."""
    appointment = Appointment(
        patient=patient,
        doctor=doctor,
        appointment_date=appointment_date,
        start_time=start_time,
        end_time=end_time,
        status=Appointment.Status.BOOKED,
        booking_source=booking_source,
        payment_method=payment_method,
        payment_status=Appointment.PaymentStatus.PENDING,
        consultation_fee_snapshot=doctor.consultation_fee,
        patient_note=patient_note,
        created_by=created_by,
    )
    appointment.full_clean()
    try:
        appointment.save()
    except IntegrityError as exc:
        raise SlotConflictError("This time slot is already booked.") from exc
    return appointment


@transaction.atomic
def create_patient_appointment(
    *,
    actor: User,
    doctor_id: UUID,
    appointment_date: date,
    start_time: time,
    end_time: time,
    payment_method: str,
    booking_source: str = Appointment.BookingSource.PATIENT_MANUAL,
    patient_note: str = "",
) -> Appointment:
    """Book an appointment for the authenticated PATIENT user."""
    if not actor.is_authenticated or actor.role != User.Role.PATIENT or not actor.is_active:
        raise PermissionDenied("Only active patient accounts can create patient bookings.")

    if booking_source not in (
        Appointment.BookingSource.PATIENT_MANUAL,
        Appointment.BookingSource.PATIENT_AI,
    ):
        raise DRFValidationError({"booking_source": ["Invalid booking source for patient."]})

    if payment_method not in (
        Appointment.PaymentMethod.RAZORPAY,
        Appointment.PaymentMethod.PAY_AT_COUNTER,
    ):
        raise DRFValidationError({"payment_method": ["Invalid payment method."]})

    doctor = _lock_active_doctor(doctor_id)
    _validate_booking_date_and_slot(
        doctor=doctor,
        appointment_date=appointment_date,
        start_time=start_time,
        end_time=end_time,
    )
    _ensure_slot_is_free(
        doctor=doctor,
        appointment_date=appointment_date,
        start_time=start_time,
        end_time=end_time,
    )

    appointment = _persist_appointment(
        patient=actor,
        doctor=doctor,
        appointment_date=appointment_date,
        start_time=start_time,
        end_time=end_time,
        booking_source=booking_source,
        payment_method=payment_method,
        patient_note=patient_note,
        created_by=actor,
    )
    logger.info(
        "Patient booked appointment appointment_id=%s doctor_id=%s", appointment.id, doctor.id
    )
    return appointment


@transaction.atomic
def create_admin_appointment(
    *,
    actor: User,
    patient_id: UUID,
    doctor_id: UUID,
    appointment_date: date,
    start_time: time,
    end_time: time,
    booking_source: str = Appointment.BookingSource.ADMIN_MANUAL,
    patient_note: str = "",
) -> Appointment:
    """Book an appointment on behalf of an existing active patient (always PAY_AT_COUNTER)."""
    if not actor.is_authenticated or actor.role != User.Role.ADMIN or not actor.is_active:
        raise PermissionDenied("Only active admin accounts can create admin bookings.")

    if booking_source not in (
        Appointment.BookingSource.ADMIN_MANUAL,
        Appointment.BookingSource.ADMIN_AI,
    ):
        raise DRFValidationError({"booking_source": ["Invalid booking source for admin."]})

    patient = User.objects.filter(pk=patient_id, role=User.Role.PATIENT, is_active=True).first()
    if patient is None:
        raise DRFValidationError({"patient": ["Active patient account not found."]})

    doctor = _lock_active_doctor(doctor_id)
    _validate_booking_date_and_slot(
        doctor=doctor,
        appointment_date=appointment_date,
        start_time=start_time,
        end_time=end_time,
    )
    _ensure_slot_is_free(
        doctor=doctor,
        appointment_date=appointment_date,
        start_time=start_time,
        end_time=end_time,
    )

    appointment = _persist_appointment(
        patient=patient,
        doctor=doctor,
        appointment_date=appointment_date,
        start_time=start_time,
        end_time=end_time,
        booking_source=booking_source,
        payment_method=Appointment.PaymentMethod.PAY_AT_COUNTER,
        patient_note=patient_note,
        created_by=actor,
    )
    logger.info(
        "Admin created appointment appointment_id=%s doctor_id=%s admin_id=%s",
        appointment.id,
        doctor.id,
        actor.id,
    )
    return appointment


@transaction.atomic
def create_slot_reservation(
    *,
    patient: User,
    doctor_id: UUID,
    appointment_date: date,
    start_time: time,
    end_time: time,
    expires_at: datetime | None = None,
) -> SlotReservation:
    """Create a temporary ACTIVE slot reservation inside a doctor-locked transaction."""
    if not patient.is_authenticated or patient.role != User.Role.PATIENT or not patient.is_active:
        raise PermissionDenied("Only active patient accounts can reserve slots.")

    expiry = expires_at or (timezone.now() + timedelta(minutes=DEFAULT_RESERVATION_MINUTES))
    if expiry <= timezone.now():
        raise DRFValidationError({"expires_at": ["Reservation expiry must be in the future."]})

    doctor = _lock_active_doctor(doctor_id)
    _validate_booking_date_and_slot(
        doctor=doctor,
        appointment_date=appointment_date,
        start_time=start_time,
        end_time=end_time,
    )
    _ensure_slot_is_free(
        doctor=doctor,
        appointment_date=appointment_date,
        start_time=start_time,
        end_time=end_time,
    )

    reservation = SlotReservation(
        doctor=doctor,
        patient=patient,
        appointment_date=appointment_date,
        start_time=start_time,
        end_time=end_time,
        expires_at=expiry,
        status=SlotReservation.Status.ACTIVE,
    )
    reservation.full_clean()
    reservation.save()
    logger.info(
        "Created slot reservation reservation_id=%s doctor_id=%s", reservation.id, doctor.id
    )
    return reservation


@transaction.atomic
def convert_reservation_to_appointment(
    *,
    reservation_id: UUID,
    actor: User,
    payment_method: str = Appointment.PaymentMethod.RAZORPAY,
    booking_source: str = Appointment.BookingSource.PATIENT_MANUAL,
    patient_note: str = "",
) -> Appointment:
    """Atomically convert an active, unexpired SlotReservation into a BOOKED Appointment."""
    reservation = SlotReservation.objects.select_for_update().filter(pk=reservation_id).first()
    if reservation is None:
        raise NotFound("Slot reservation not found.")

    if actor.role != User.Role.ADMIN and reservation.patient_id != actor.id:
        raise PermissionDenied("You do not have permission to convert this reservation.")

    if reservation.status != SlotReservation.Status.ACTIVE:
        raise DRFValidationError({"status": ["Only active reservations can be converted."]})

    if reservation.expires_at <= timezone.now():
        reservation.status = SlotReservation.Status.EXPIRED
        reservation.save(update_fields=["status", "updated_at"])
        raise DRFValidationError({"expires_at": ["Slot reservation has expired."]})

    doctor = _lock_active_doctor(reservation.doctor_id)
    _validate_booking_date_and_slot(
        doctor=doctor,
        appointment_date=reservation.appointment_date,
        start_time=reservation.start_time,
        end_time=reservation.end_time,
    )
    _ensure_slot_is_free(
        doctor=doctor,
        appointment_date=reservation.appointment_date,
        start_time=reservation.start_time,
        end_time=reservation.end_time,
        exclude_reservation_id=reservation.id,
    )

    appointment = _persist_appointment(
        patient=reservation.patient,
        doctor=doctor,
        appointment_date=reservation.appointment_date,
        start_time=reservation.start_time,
        end_time=reservation.end_time,
        booking_source=booking_source,
        payment_method=payment_method,
        patient_note=patient_note,
        created_by=actor,
    )
    reservation.status = SlotReservation.Status.CONVERTED
    reservation.save(update_fields=["status", "updated_at"])
    logger.info("Converted reservation_id=%s to appointment_id=%s", reservation.id, appointment.id)
    return appointment


def expire_slot_reservations() -> int:
    """Mark all outdated ACTIVE slot reservations as EXPIRED and return the count updated."""
    return SlotReservation.objects.filter(
        status=SlotReservation.Status.ACTIVE,
        expires_at__lte=timezone.now(),
    ).update(status=SlotReservation.Status.EXPIRED, updated_at=timezone.now())


@transaction.atomic
def cancel_appointment(
    *,
    appointment_id: UUID,
    actor: User,
    reason: str = "",
) -> Appointment:
    """Cancel an eligible BOOKED appointment and release matching active reservations."""
    appointment = (
        Appointment.objects.select_for_update()
        .select_related("doctor", "patient")
        .filter(pk=appointment_id)
        .first()
    )
    if appointment is None:
        raise NotFound("Appointment not found.")

    if actor.role != User.Role.ADMIN and appointment.patient_id != actor.id:
        raise PermissionDenied("You do not have permission to cancel this appointment.")

    if appointment.status == Appointment.Status.CANCELLED:
        raise DRFValidationError({"status": ["Appointment is already cancelled."]})
    if appointment.status == Appointment.Status.COMPLETED:
        raise DRFValidationError({"status": ["Completed appointments cannot be cancelled."]})

    appointment.status = Appointment.Status.CANCELLED
    appointment.cancelled_at = timezone.now()
    appointment.cancellation_reason = reason
    appointment.save(update_fields=["status", "cancelled_at", "cancellation_reason", "updated_at"])

    SlotReservation.objects.filter(
        doctor_id=appointment.doctor_id,
        patient_id=appointment.patient_id,
        appointment_date=appointment.appointment_date,
        start_time=appointment.start_time,
        end_time=appointment.end_time,
        status=SlotReservation.Status.ACTIVE,
    ).update(status=SlotReservation.Status.RELEASED, updated_at=timezone.now())

    logger.info("Cancelled appointment_id=%s actor_id=%s", appointment.id, actor.id)
    return appointment


@transaction.atomic
def complete_appointment(*, appointment_id: UUID, actor: User) -> Appointment:
    """Mark a BOOKED appointment as COMPLETED (Admin only)."""
    if not actor.is_authenticated or actor.role != User.Role.ADMIN:
        raise PermissionDenied("Only administrators can complete appointments.")

    appointment = (
        Appointment.objects.select_for_update()
        .select_related("doctor", "patient")
        .filter(pk=appointment_id)
        .first()
    )
    if appointment is None:
        raise NotFound("Appointment not found.")

    if appointment.status != Appointment.Status.BOOKED:
        raise DRFValidationError(
            {"status": ["Only BOOKED appointments can be marked as COMPLETED."]}
        )

    appointment.status = Appointment.Status.COMPLETED
    appointment.save(update_fields=["status", "updated_at"])
    logger.info("Completed appointment_id=%s admin_id=%s", appointment.id, actor.id)
    return appointment


@transaction.atomic
def update_admin_appointment(
    *,
    appointment: Appointment,
    data: dict[str, Any],
) -> Appointment:
    """Update permitted administrative fields (patient_note, payment_status) on an appointment."""
    update_fields: list[str] = []
    for field in ("patient_note", "payment_status"):
        if field in data:
            setattr(appointment, field, data[field])
            update_fields.append(field)

    if update_fields:
        update_fields.append("updated_at")
        appointment.save(update_fields=update_fields)
    return appointment
