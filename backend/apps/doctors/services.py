"""Business logic and query services for doctors, schedules, and availability."""

import logging
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone
from rest_framework.exceptions import NotFound
from rest_framework.exceptions import ValidationError as DRFValidationError

from .models import Doctor, DoctorSchedule

logger = logging.getLogger(__name__)


def get_doctors_queryset(
    *,
    include_inactive: bool = False,
    specialization: str | None = None,
    is_active: bool | None = None,
    search: str | None = None,
) -> QuerySet[Doctor]:
    """Return filtered Doctor queryset using database-level filtering."""
    qs = Doctor.objects.all()

    if not include_inactive:
        qs = qs.filter(is_active=True)
    elif is_active is not None:
        qs = qs.filter(is_active=is_active)

    if specialization:
        qs = qs.filter(specialization__iexact=specialization.strip())

    if search:
        term = search.strip()
        if term:
            qs = qs.filter(Q(full_name__icontains=term) | Q(specialization__icontains=term))

    return qs


@transaction.atomic
def create_doctor(**data: Any) -> Doctor:
    """Create and validate a new Doctor record."""
    doctor = Doctor(**data)
    doctor.full_clean()
    doctor.save()
    logger.info("Created doctor record doctor_id=%s", doctor.id)
    return doctor


@transaction.atomic
def update_doctor(*, doctor: Doctor, **data: Any) -> Doctor:
    """Update and validate an existing Doctor record."""
    for field, value in data.items():
        setattr(doctor, field, value)
    doctor.full_clean()
    doctor.save()
    logger.info("Updated doctor record doctor_id=%s", doctor.id)
    return doctor


@transaction.atomic
def deactivate_doctor(*, doctor: Doctor) -> Doctor:
    """Soft-deactivate a doctor instead of permanently deleting the record."""
    if doctor.is_active:
        doctor.is_active = False
        doctor.save(update_fields=["is_active", "updated_at"])
        logger.info("Deactivated doctor record doctor_id=%s", doctor.id)
    return doctor


def get_doctor_schedules_queryset(
    *,
    doctor: Doctor,
    include_inactive: bool = False,
    weekday: int | None = None,
    is_active: bool | None = None,
) -> QuerySet[DoctorSchedule]:
    """Return schedules for a doctor with select_related('doctor') to avoid N+1 queries."""
    qs = DoctorSchedule.objects.select_related("doctor").filter(doctor=doctor)

    if not include_inactive:
        qs = qs.filter(is_active=True)
    elif is_active is not None:
        qs = qs.filter(is_active=is_active)

    if weekday is not None:
        qs = qs.filter(weekday=weekday)

    return qs


@transaction.atomic
def create_schedule(*, doctor_id: UUID, **data: Any) -> DoctorSchedule:
    """
    Create a schedule for the specified doctor.

    Locks the parent Doctor row with select_for_update() to serialize concurrent
    schedule writes for the same doctor and prevent overlapping schedules.
    """
    doctor = Doctor.objects.select_for_update().filter(pk=doctor_id).first()
    if doctor is None:
        raise NotFound("Doctor not found.")

    schedule = DoctorSchedule(doctor=doctor, **data)
    schedule.full_clean()
    schedule.save()
    logger.info("Created schedule schedule_id=%s doctor_id=%s", schedule.id, doctor.id)
    return schedule


@transaction.atomic
def update_schedule(*, schedule: DoctorSchedule, **data: Any) -> DoctorSchedule:
    """
    Update a schedule while locking the parent Doctor row to prevent overlap races.
    """
    Doctor.objects.select_for_update().get(pk=schedule.doctor_id)
    for field, value in data.items():
        setattr(schedule, field, value)
    schedule.full_clean()
    schedule.save()
    logger.info("Updated schedule schedule_id=%s", schedule.id)
    return schedule


@transaction.atomic
def deactivate_schedule(*, schedule: DoctorSchedule) -> DoctorSchedule:
    """Soft-deactivate a schedule instead of permanently deleting it."""
    if schedule.is_active:
        schedule.is_active = False
        schedule.save(update_fields=["is_active", "updated_at"])
        logger.info("Deactivated schedule schedule_id=%s", schedule.id)
    return schedule


def parse_and_validate_target_date(date_str: str | None) -> date:
    """Validate YYYY-MM-DD date string and reject past dates in the clinic timezone."""
    if not date_str:
        raise DRFValidationError({"date": ["Query parameter 'date' (YYYY-MM-DD) is required."]})

    try:
        target_date = date.fromisoformat(date_str.strip())
    except ValueError as exc:
        raise DRFValidationError({"date": ["Invalid date format. Expected YYYY-MM-DD."]}) from exc

    clinic_today = timezone.localdate()
    if target_date < clinic_today:
        raise DRFValidationError({"date": ["Cannot query availability for a past date."]})

    return target_date


def _time_overlaps_break(
    slot_start: datetime,
    slot_end: datetime,
    break_start_dt: datetime | None,
    break_end_dt: datetime | None,
) -> bool:
    """Return True if [slot_start, slot_end) overlaps [break_start_dt, break_end_dt)."""
    if break_start_dt is None or break_end_dt is None:
        return False
    return slot_start < break_end_dt and slot_end > break_start_dt


def generate_schedule_slot_pairs(
    *,
    schedule: DoctorSchedule,
    target_date: date,
) -> list[tuple[Any, Any]]:
    """
    Generate candidate (start_time, end_time) time pairs for a single active schedule.

    Uses the clinic's configured timezone consistently.
    """
    if not schedule.is_active:
        return []

    tz = timezone.get_current_timezone()
    start_dt = timezone.make_aware(datetime.combine(target_date, schedule.start_time), tz)
    end_dt = timezone.make_aware(datetime.combine(target_date, schedule.end_time), tz)

    break_start_dt: datetime | None = None
    break_end_dt: datetime | None = None
    if schedule.break_start is not None and schedule.break_end is not None:
        break_start_dt = timezone.make_aware(
            datetime.combine(target_date, schedule.break_start), tz
        )
        break_end_dt = timezone.make_aware(datetime.combine(target_date, schedule.break_end), tz)

    duration = timedelta(minutes=schedule.slot_duration_minutes)
    pairs: list[tuple[Any, Any]] = []
    cursor = start_dt

    while cursor + duration <= end_dt:
        slot_end = cursor + duration
        if not _time_overlaps_break(cursor, slot_end, break_start_dt, break_end_dt):
            pairs.append((cursor.time(), slot_end.time()))
        cursor = slot_end

    return pairs


def _intervals_overlap(start_a: Any, end_a: Any, start_b: Any, end_b: Any) -> bool:
    """Return True if [start_a, end_a) overlaps [start_b, end_b)."""
    return start_a < end_b and end_a > start_b


def get_doctor_availability(*, doctor_id: UUID, date_str: str | None) -> dict[str, Any]:
    """
    Compute genuinely available appointment slots for an active doctor on a date.

    Excludes slots overlapping BOOKED/COMPLETED appointments and ACTIVE unexpired
    SlotReservations. Ignores CANCELLED appointments and EXPIRED/RELEASED/CONVERTED
    reservations.
    """
    from apps.appointments.models import Appointment, SlotReservation

    target_date = parse_and_validate_target_date(date_str)

    doctor = Doctor.objects.filter(pk=doctor_id, is_active=True).first()
    if doctor is None:
        raise NotFound("Active doctor not found.")

    weekday = target_date.weekday()
    schedules = DoctorSchedule.objects.filter(
        doctor=doctor,
        weekday=weekday,
        is_active=True,
    ).order_by("start_time")

    candidate_pairs: list[tuple[Any, Any]] = []
    for schedule in schedules:
        candidate_pairs.extend(
            generate_schedule_slot_pairs(schedule=schedule, target_date=target_date)
        )

    if not candidate_pairs:
        return {
            "doctor_id": str(doctor.id),
            "date": target_date.isoformat(),
            "weekday": weekday,
            "timezone": timezone.get_current_timezone_name(),
            "available_slots": [],
        }

    occupied_appointments = list(
        Appointment.objects.filter(
            doctor=doctor,
            appointment_date=target_date,
            status__in=[Appointment.Status.BOOKED, Appointment.Status.COMPLETED],
        ).values_list("start_time", "end_time")
    )

    active_reservations = list(
        SlotReservation.objects.filter(
            doctor=doctor,
            appointment_date=target_date,
            status=SlotReservation.Status.ACTIVE,
            expires_at__gt=timezone.now(),
        ).values_list("start_time", "end_time")
    )

    blocked_intervals = occupied_appointments + active_reservations
    available_slots = [
        {
            "start_time": slot_start.strftime("%H:%M"),
            "end_time": slot_end.strftime("%H:%M"),
        }
        for slot_start, slot_end in candidate_pairs
        if not any(
            _intervals_overlap(slot_start, slot_end, b_start, b_end)
            for b_start, b_end in blocked_intervals
        )
    ]

    return {
        "doctor_id": str(doctor.id),
        "date": target_date.isoformat(),
        "weekday": weekday,
        "timezone": timezone.get_current_timezone_name(),
        "available_slots": available_slots,
    }
