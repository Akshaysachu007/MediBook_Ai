"""Model and invariant validation tests for Doctor and DoctorSchedule."""

import uuid
from datetime import time
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from apps.doctors.models import Doctor, DoctorSchedule


@pytest.mark.django_db
class TestDoctorModel:
    def test_create_doctor_with_uuid_and_decimal_fee(self):
        doctor = Doctor.objects.create(
            full_name="Dr. Ananya Sharma",
            specialization="Cardiology",
            qualification="MD, DM (Cardiology)",
            experience_years=12,
            consultation_fee=Decimal("850.00"),
        )
        assert isinstance(doctor.id, uuid.UUID)
        assert doctor.is_active is True
        assert doctor.consultation_fee == Decimal("850.00")

    def test_negative_experience_rejected(self):
        doctor = Doctor(
            full_name="Dr. Test",
            specialization="General",
            qualification="MBBS",
            experience_years=-1,
            consultation_fee=Decimal("500.00"),
        )
        with pytest.raises(ValidationError):
            doctor.full_clean()

    def test_negative_consultation_fee_rejected(self):
        doctor = Doctor(
            full_name="Dr. Test",
            specialization="General",
            qualification="MBBS",
            experience_years=5,
            consultation_fee=Decimal("-10.00"),
        )
        with pytest.raises(ValidationError):
            doctor.full_clean()

    def test_doctor_deactivation_keeps_record(self):
        doctor = Doctor.objects.create(
            full_name="Dr. Keep",
            specialization="Dermatology",
            qualification="MD",
            experience_years=8,
            consultation_fee=Decimal("600.00"),
        )
        doctor.is_active = False
        doctor.save(update_fields=["is_active"])
        assert Doctor.objects.filter(pk=doctor.pk, is_active=False).exists()


@pytest.mark.django_db
class TestDoctorScheduleModel:
    def setup_method(self):
        self.doctor = Doctor.objects.create(
            full_name="Dr. Vikram Rao",
            specialization="Orthopedics",
            qualification="MS (Ortho)",
            experience_years=10,
            consultation_fee=Decimal("700.00"),
        )

    def test_valid_schedule_creation(self):
        schedule = DoctorSchedule(
            doctor=self.doctor,
            weekday=DoctorSchedule.Weekday.MONDAY,
            start_time=time(9, 0),
            end_time=time(17, 0),
            slot_duration_minutes=30,
            break_start=time(13, 0),
            break_end=time(14, 0),
        )
        schedule.full_clean()
        schedule.save()
        assert isinstance(schedule.id, uuid.UUID)
        assert schedule.is_active is True

    def test_end_time_before_start_time_rejected(self):
        schedule = DoctorSchedule(
            doctor=self.doctor,
            weekday=DoctorSchedule.Weekday.MONDAY,
            start_time=time(17, 0),
            end_time=time(9, 0),
            slot_duration_minutes=30,
        )
        with pytest.raises(ValidationError):
            schedule.full_clean()

    def test_zero_or_negative_slot_duration_rejected(self):
        schedule = DoctorSchedule(
            doctor=self.doctor,
            weekday=DoctorSchedule.Weekday.MONDAY,
            start_time=time(9, 0),
            end_time=time(12, 0),
            slot_duration_minutes=0,
        )
        with pytest.raises(ValidationError):
            schedule.full_clean()

    def test_partial_break_fields_rejected(self):
        schedule = DoctorSchedule(
            doctor=self.doctor,
            weekday=DoctorSchedule.Weekday.MONDAY,
            start_time=time(9, 0),
            end_time=time(17, 0),
            slot_duration_minutes=30,
            break_start=time(13, 0),
            break_end=None,
        )
        with pytest.raises(ValidationError):
            schedule.full_clean()

    def test_break_outside_working_hours_rejected(self):
        schedule = DoctorSchedule(
            doctor=self.doctor,
            weekday=DoctorSchedule.Weekday.MONDAY,
            start_time=time(9, 0),
            end_time=time(17, 0),
            slot_duration_minutes=30,
            break_start=time(16, 30),
            break_end=time(17, 30),
        )
        with pytest.raises(ValidationError):
            schedule.full_clean()

    def test_break_end_before_break_start_rejected(self):
        schedule = DoctorSchedule(
            doctor=self.doctor,
            weekday=DoctorSchedule.Weekday.MONDAY,
            start_time=time(9, 0),
            end_time=time(17, 0),
            slot_duration_minutes=30,
            break_start=time(14, 0),
            break_end=time(13, 0),
        )
        with pytest.raises(ValidationError):
            schedule.full_clean()

    def test_overlapping_schedule_rejected_on_create_and_update(self):
        DoctorSchedule.objects.create(
            doctor=self.doctor,
            weekday=DoctorSchedule.Weekday.TUESDAY,
            start_time=time(9, 0),
            end_time=time(13, 0),
            slot_duration_minutes=30,
        )
        overlapping = DoctorSchedule(
            doctor=self.doctor,
            weekday=DoctorSchedule.Weekday.TUESDAY,
            start_time=time(12, 0),
            end_time=time(16, 0),
            slot_duration_minutes=30,
        )
        with pytest.raises(ValidationError):
            overlapping.full_clean()

        # Non-overlapping afternoon schedule succeeds, then updating it to overlap fails
        afternoon = DoctorSchedule.objects.create(
            doctor=self.doctor,
            weekday=DoctorSchedule.Weekday.TUESDAY,
            start_time=time(14, 0),
            end_time=time(18, 0),
            slot_duration_minutes=30,
        )
        afternoon.start_time = time(12, 30)
        with pytest.raises(ValidationError):
            afternoon.full_clean()

    def test_inactive_doctor_cannot_receive_active_schedule(self):
        self.doctor.is_active = False
        self.doctor.save(update_fields=["is_active"])

        schedule = DoctorSchedule(
            doctor=self.doctor,
            weekday=DoctorSchedule.Weekday.WEDNESDAY,
            start_time=time(9, 0),
            end_time=time(12, 0),
            slot_duration_minutes=30,
            is_active=True,
        )
        with pytest.raises(ValidationError):
            schedule.full_clean()
