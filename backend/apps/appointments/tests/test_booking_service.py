"""Tests for Appointment model and centralized booking service rules."""

from datetime import date, time, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError as DRFValidationError

from apps.accounts.models import User
from apps.accounts.services import register_patient
from apps.appointments.models import Appointment
from apps.appointments.services import (
    SlotConflictError,
    create_admin_appointment,
    create_patient_appointment,
)
from apps.doctors.models import Doctor, DoctorSchedule


def _next_monday() -> date:
    today = timezone.localdate()
    return today + timedelta(days=(0 - today.weekday()) % 7)


@pytest.mark.django_db
class TestBookingService:
    def setup_method(self):
        self.patient = register_patient(
            email="bookpatient@example.com",
            password="PatientPassword!123",
            first_name="Asha",
            last_name="Verma",
        )
        self.patient2 = register_patient(
            email="bookpatient2@example.com",
            password="PatientPassword!123",
            first_name="Rohan",
            last_name="Mehta",
        )
        self.admin = User.objects.create_superuser(
            email="bookadmin@example.com",
            password="AdminPassword!123",
            first_name="Clinic",
            last_name="Admin",
        )
        self.doctor = Doctor.objects.create(
            full_name="Dr. Ananya Sharma",
            specialization="Cardiology",
            qualification="MD, DM",
            experience_years=12,
            consultation_fee=Decimal("800.00"),
            is_active=True,
        )
        DoctorSchedule.objects.create(
            doctor=self.doctor,
            weekday=DoctorSchedule.Weekday.MONDAY,
            start_time=time(9, 0),
            end_time=time(12, 0),
            slot_duration_minutes=30,
            break_start=time(10, 0),
            break_end=time(11, 0),
            is_active=True,
        )
        self.monday = _next_monday()

    def test_valid_patient_booking_and_fee_snapshot(self):
        appt = create_patient_appointment(
            actor=self.patient,
            doctor_id=self.doctor.id,
            appointment_date=self.monday,
            start_time=time(9, 0),
            end_time=time(9, 30),
            payment_method=Appointment.PaymentMethod.RAZORPAY,
        )
        assert appt.status == Appointment.Status.BOOKED
        assert appt.consultation_fee_snapshot == Decimal("800.00")
        assert appt.created_by == self.patient

        # Later fee change must not mutate existing snapshot
        self.doctor.consultation_fee = Decimal("1500.00")
        self.doctor.save(update_fields=["consultation_fee"])
        appt.refresh_from_db()
        assert appt.consultation_fee_snapshot == Decimal("800.00")

    def test_past_date_rejected(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        with pytest.raises(DRFValidationError):
            create_patient_appointment(
                actor=self.patient,
                doctor_id=self.doctor.id,
                appointment_date=yesterday,
                start_time=time(9, 0),
                end_time=time(9, 30),
                payment_method=Appointment.PaymentMethod.PAY_AT_COUNTER,
            )

    def test_inactive_doctor_rejected(self):
        self.doctor.is_active = False
        self.doctor.save(update_fields=["is_active"])
        with pytest.raises(DRFValidationError):
            create_patient_appointment(
                actor=self.patient,
                doctor_id=self.doctor.id,
                appointment_date=self.monday,
                start_time=time(9, 0),
                end_time=time(9, 30),
                payment_method=Appointment.PaymentMethod.PAY_AT_COUNTER,
            )

    def test_break_time_and_invalid_slot_rejected(self):
        # Break slot 10:00-10:30
        with pytest.raises(DRFValidationError):
            create_patient_appointment(
                actor=self.patient,
                doctor_id=self.doctor.id,
                appointment_date=self.monday,
                start_time=time(10, 0),
                end_time=time(10, 30),
                payment_method=Appointment.PaymentMethod.PAY_AT_COUNTER,
            )
        # Non-slot duration 09:00-09:15
        with pytest.raises(DRFValidationError):
            create_patient_appointment(
                actor=self.patient,
                doctor_id=self.doctor.id,
                appointment_date=self.monday,
                start_time=time(9, 0),
                end_time=time(9, 15),
                payment_method=Appointment.PaymentMethod.PAY_AT_COUNTER,
            )

    def test_duplicate_booking_rejected(self):
        create_patient_appointment(
            actor=self.patient,
            doctor_id=self.doctor.id,
            appointment_date=self.monday,
            start_time=time(9, 0),
            end_time=time(9, 30),
            payment_method=Appointment.PaymentMethod.PAY_AT_COUNTER,
        )
        with pytest.raises(SlotConflictError):
            create_patient_appointment(
                actor=self.patient2,
                doctor_id=self.doctor.id,
                appointment_date=self.monday,
                start_time=time(9, 0),
                end_time=time(9, 30),
                payment_method=Appointment.PaymentMethod.RAZORPAY,
            )

    def test_patient_cannot_use_admin_booking_source(self):
        with pytest.raises(DRFValidationError):
            create_patient_appointment(
                actor=self.patient,
                doctor_id=self.doctor.id,
                appointment_date=self.monday,
                start_time=time(9, 0),
                end_time=time(9, 30),
                payment_method=Appointment.PaymentMethod.PAY_AT_COUNTER,
                booking_source=Appointment.BookingSource.ADMIN_MANUAL,
            )

    def test_admin_booking_forces_pay_at_counter_and_records_created_by(self):
        appt = create_admin_appointment(
            actor=self.admin,
            patient_id=self.patient.id,
            doctor_id=self.doctor.id,
            appointment_date=self.monday,
            start_time=time(11, 0),
            end_time=time(11, 30),
        )
        assert appt.patient == self.patient
        assert appt.created_by == self.admin
        assert appt.payment_method == Appointment.PaymentMethod.PAY_AT_COUNTER
        assert appt.payment_status == Appointment.PaymentStatus.PENDING
        assert appt.status == Appointment.Status.BOOKED
