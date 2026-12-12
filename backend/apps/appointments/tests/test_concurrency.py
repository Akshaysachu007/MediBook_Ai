"""PostgreSQL-backed concurrency test for double-booking prevention."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, time, timedelta
from decimal import Decimal

import pytest
from django.db import close_old_connections, connection
from django.utils import timezone

from apps.accounts.services import register_patient
from apps.appointments.models import Appointment
from apps.appointments.services import SlotConflictError, create_patient_appointment
from apps.doctors.models import Doctor, DoctorSchedule


def _next_thursday() -> date:
    today = timezone.localdate()
    return today + timedelta(days=(3 - today.weekday()) % 7)


@pytest.mark.django_db(transaction=True)
def test_concurrent_bookings_for_same_slot_allow_only_one_success():
    if connection.vendor != "postgresql":
        pytest.skip("PostgreSQL row-lock concurrency test requires PostgreSQL")

    patient1 = register_patient(
        email="conc1@example.com",
        password="PatientPassword!123",
        first_name="Conc",
        last_name="One",
    )
    patient2 = register_patient(
        email="conc2@example.com",
        password="PatientPassword!123",
        first_name="Conc",
        last_name="Two",
    )
    doctor = Doctor.objects.create(
        full_name="Dr. Concurrency",
        specialization="Cardiology",
        qualification="MD",
        experience_years=10,
        consultation_fee=Decimal("750.00"),
    )
    DoctorSchedule.objects.create(
        doctor=doctor,
        weekday=DoctorSchedule.Weekday.THURSDAY,
        start_time=time(9, 0),
        end_time=time(11, 0),
        slot_duration_minutes=30,
    )
    thursday = _next_thursday()

    def _book(actor):
        close_old_connections()
        try:
            appt = create_patient_appointment(
                actor=actor,
                doctor_id=doctor.id,
                appointment_date=thursday,
                start_time=time(9, 0),
                end_time=time(9, 30),
                payment_method=Appointment.PaymentMethod.PAY_AT_COUNTER,
            )
            return ("ok", appt.id)
        except SlotConflictError:
            return ("conflict", None)
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(_book, [patient1, patient2]))

    outcomes = [r[0] for r in results]
    assert outcomes.count("ok") == 1
    assert outcomes.count("conflict") == 1
    assert (
        Appointment.objects.filter(
            doctor=doctor,
            appointment_date=thursday,
            start_time=time(9, 0),
            status=Appointment.Status.BOOKED,
        ).count()
        == 1
    )
