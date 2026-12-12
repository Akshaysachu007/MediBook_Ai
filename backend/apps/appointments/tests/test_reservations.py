"""Tests for SlotReservation lifecycle, expiration, conversion, and availability blocking."""

from datetime import date, time, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError as DRFValidationError

from apps.accounts.services import register_patient
from apps.appointments.models import Appointment, SlotReservation
from apps.appointments.services import (
    SlotConflictError,
    check_doctor_availability,
    convert_reservation_to_appointment,
    create_slot_reservation,
    expire_slot_reservations,
)
from apps.doctors.models import Doctor, DoctorSchedule


def _next_tuesday() -> date:
    today = timezone.localdate()
    return today + timedelta(days=(1 - today.weekday()) % 7)


@pytest.mark.django_db
class TestSlotReservation:
    def setup_method(self):
        self.patient = register_patient(
            email="respatient@example.com",
            password="PatientPassword!123",
            first_name="Res",
            last_name="Patient",
        )
        self.patient2 = register_patient(
            email="respatient2@example.com",
            password="PatientPassword!123",
            first_name="Res2",
            last_name="Patient",
        )
        self.doctor = Doctor.objects.create(
            full_name="Dr. Reservation",
            specialization="Neurology",
            qualification="DM",
            experience_years=10,
            consultation_fee=Decimal("900.00"),
        )
        DoctorSchedule.objects.create(
            doctor=self.doctor,
            weekday=DoctorSchedule.Weekday.TUESDAY,
            start_time=time(9, 0),
            end_time=time(11, 0),
            slot_duration_minutes=30,
        )
        self.tuesday = _next_tuesday()

    def test_active_reservation_blocks_availability_and_duplicate_reservation(self):
        create_slot_reservation(
            patient=self.patient,
            doctor_id=self.doctor.id,
            appointment_date=self.tuesday,
            start_time=time(9, 0),
            end_time=time(9, 30),
        )

        avail = check_doctor_availability(
            doctor_id=self.doctor.id, date_str=self.tuesday.isoformat()
        )
        starts = [s["start_time"] for s in avail["available_slots"]]
        assert "09:00" not in starts
        assert "09:30" in starts

        with pytest.raises(SlotConflictError):
            create_slot_reservation(
                patient=self.patient2,
                doctor_id=self.doctor.id,
                appointment_date=self.tuesday,
                start_time=time(9, 0),
                end_time=time(9, 30),
            )

    def test_expired_reservation_does_not_block_even_if_status_still_active(self):
        SlotReservation.objects.create(
            doctor=self.doctor,
            patient=self.patient,
            appointment_date=self.tuesday,
            start_time=time(9, 0),
            end_time=time(9, 30),
            expires_at=timezone.now() - timedelta(minutes=1),
            status=SlotReservation.Status.ACTIVE,
        )

        avail = check_doctor_availability(
            doctor_id=self.doctor.id, date_str=self.tuesday.isoformat()
        )
        assert any(s["start_time"] == "09:00" for s in avail["available_slots"])

        # Another patient can reserve the slot
        new_res = create_slot_reservation(
            patient=self.patient2,
            doctor_id=self.doctor.id,
            appointment_date=self.tuesday,
            start_time=time(9, 0),
            end_time=time(9, 30),
        )
        assert new_res.status == SlotReservation.Status.ACTIVE

    def test_expire_slot_reservations_service(self):
        res = SlotReservation.objects.create(
            doctor=self.doctor,
            patient=self.patient,
            appointment_date=self.tuesday,
            start_time=time(9, 30),
            end_time=time(10, 0),
            expires_at=timezone.now() - timedelta(seconds=5),
            status=SlotReservation.Status.ACTIVE,
        )
        updated_count = expire_slot_reservations()
        assert updated_count == 1
        res.refresh_from_db()
        assert res.status == SlotReservation.Status.EXPIRED

    def test_released_reservation_does_not_block(self):
        res = create_slot_reservation(
            patient=self.patient,
            doctor_id=self.doctor.id,
            appointment_date=self.tuesday,
            start_time=time(10, 0),
            end_time=time(10, 30),
        )
        res.status = SlotReservation.Status.RELEASED
        res.save(update_fields=["status"])

        avail = check_doctor_availability(
            doctor_id=self.doctor.id, date_str=self.tuesday.isoformat()
        )
        assert any(s["start_time"] == "10:00" for s in avail["available_slots"])

    def test_convert_reservation_to_appointment(self):
        res = create_slot_reservation(
            patient=self.patient,
            doctor_id=self.doctor.id,
            appointment_date=self.tuesday,
            start_time=time(10, 30),
            end_time=time(11, 0),
        )
        appt = convert_reservation_to_appointment(
            reservation_id=res.id,
            actor=self.patient,
            payment_method=Appointment.PaymentMethod.RAZORPAY,
        )
        res.refresh_from_db()
        assert res.status == SlotReservation.Status.CONVERTED
        assert appt.status == Appointment.Status.BOOKED
        assert appt.consultation_fee_snapshot == Decimal("900.00")

        # Converting again must fail
        with pytest.raises(DRFValidationError):
            convert_reservation_to_appointment(reservation_id=res.id, actor=self.patient)

    def test_past_expiry_rejected_on_creation(self):
        with pytest.raises(DRFValidationError):
            create_slot_reservation(
                patient=self.patient,
                doctor_id=self.doctor.id,
                appointment_date=self.tuesday,
                start_time=time(9, 0),
                end_time=time(9, 30),
                expires_at=timezone.now() - timedelta(minutes=5),
            )
