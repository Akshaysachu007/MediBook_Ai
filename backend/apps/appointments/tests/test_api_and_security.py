"""API, security, cancellation, completion, availability, and query-count tests."""

from datetime import date, time, timedelta
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.services import register_patient
from apps.appointments.models import Appointment
from apps.doctors.models import Doctor, DoctorSchedule


def _next_wednesday() -> date:
    today = timezone.localdate()
    return today + timedelta(days=(2 - today.weekday()) % 7)


@pytest.mark.django_db
class TestAppointmentAPIAndSecurity:
    def setup_method(self):
        self.client = APIClient()
        self.patient1 = register_patient(
            email="apip1@example.com",
            password="PatientPassword!123",
            first_name="Patient",
            last_name="One",
        )
        self.patient2 = register_patient(
            email="apip2@example.com",
            password="PatientPassword!123",
            first_name="Patient",
            last_name="Two",
        )
        self.admin = User.objects.create_superuser(
            email="apiapptadmin@example.com",
            password="AdminPassword!123",
            first_name="Clinic",
            last_name="Admin",
        )
        self.doctor = Doctor.objects.create(
            full_name="Dr. API Test",
            specialization="General Medicine",
            qualification="MBBS",
            experience_years=8,
            consultation_fee=Decimal("500.00"),
        )
        DoctorSchedule.objects.create(
            doctor=self.doctor,
            weekday=DoctorSchedule.Weekday.WEDNESDAY,
            start_time=time(9, 0),
            end_time=time(11, 0),
            slot_duration_minutes=30,
        )
        self.wednesday = _next_wednesday()

    def test_patient_can_book_and_list_own_appointments_only(self):
        self.client.force_authenticate(user=self.patient1)
        res = self.client.post(
            reverse("appointments:appointment-create"),
            {
                "doctor": str(self.doctor.id),
                "appointment_date": self.wednesday.isoformat(),
                "start_time": "09:00:00",
                "end_time": "09:30:00",
                "payment_method": "PAY_AT_COUNTER",
            },
            format="json",
        )
        assert res.status_code == status.HTTP_201_CREATED
        appt_id = res.data["id"]

        # Availability immediately excludes booked slot
        avail = self.client.get(
            reverse("doctors:doctor-availability", kwargs={"id": self.doctor.id}),
            {"date": self.wednesday.isoformat()},
        )
        assert "09:00" not in [s["start_time"] for s in avail.data["available_slots"]]

        # Patient 2 cannot see Patient 1's appointment in /my/ or detail
        self.client.force_authenticate(user=self.patient2)
        my_res = self.client.get(reverse("appointments:my-appointments"))
        assert my_res.data["count"] == 0
        detail_res = self.client.get(
            reverse("appointments:appointment-detail", kwargs={"id": appt_id})
        )
        assert detail_res.status_code == status.HTTP_403_FORBIDDEN

    def test_patient_cannot_book_for_another_patient_or_access_admin_endpoints(self):
        self.client.force_authenticate(user=self.patient1)
        bad_body = self.client.post(
            reverse("appointments:appointment-create"),
            {
                "patient": str(self.patient2.id),
                "doctor": str(self.doctor.id),
                "appointment_date": self.wednesday.isoformat(),
                "start_time": "09:00:00",
                "end_time": "09:30:00",
                "payment_method": "PAY_AT_COUNTER",
            },
            format="json",
        )
        assert bad_body.status_code == status.HTTP_400_BAD_REQUEST
        assert (
            self.client.get(reverse("admin-appointments:admin-appointment-list-create")).status_code
            == status.HTTP_403_FORBIDDEN
        )

    def test_cancellation_releases_slot_and_rejects_unauthorized_or_repeated(self):
        self.client.force_authenticate(user=self.patient1)
        create_res = self.client.post(
            reverse("appointments:appointment-create"),
            {
                "doctor": str(self.doctor.id),
                "appointment_date": self.wednesday.isoformat(),
                "start_time": "09:30:00",
                "end_time": "10:00:00",
                "payment_method": "RAZORPAY",
            },
            format="json",
        )
        appt_id = create_res.data["id"]
        cancel_url = reverse("appointments:appointment-cancel", kwargs={"id": appt_id})

        # Unauthenticated & other patient rejected
        self.client.force_authenticate(user=None)
        assert (
            self.client.post(cancel_url, {}, format="json").status_code
            == status.HTTP_401_UNAUTHORIZED
        )

        self.client.force_authenticate(user=self.patient2)
        assert (
            self.client.post(cancel_url, {}, format="json").status_code == status.HTTP_403_FORBIDDEN
        )

        # Owner cancels
        self.client.force_authenticate(user=self.patient1)
        cancel_res = self.client.post(
            cancel_url, {"cancellation_reason": "Rescheduling"}, format="json"
        )
        assert cancel_res.status_code == status.HTTP_200_OK
        assert cancel_res.data["status"] == Appointment.Status.CANCELLED
        assert cancel_res.data["cancelled_at"] is not None

        # Repeated cancel rejected cleanly
        assert (
            self.client.post(cancel_url, {}, format="json").status_code
            == status.HTTP_400_BAD_REQUEST
        )

        # Slot is available again
        avail = self.client.get(
            reverse("doctors:doctor-availability", kwargs={"id": self.doctor.id}),
            {"date": self.wednesday.isoformat()},
        )
        assert "09:30" in [s["start_time"] for s in avail.data["available_slots"]]

    def test_admin_create_patch_and_complete_lifecycle(self):
        self.client.force_authenticate(user=self.admin)
        create_res = self.client.post(
            reverse("admin-appointments:admin-appointment-list-create"),
            {
                "patient": str(self.patient1.id),
                "doctor": str(self.doctor.id),
                "appointment_date": self.wednesday.isoformat(),
                "start_time": "10:00:00",
                "end_time": "10:30:00",
            },
            format="json",
        )
        assert create_res.status_code == status.HTTP_201_CREATED
        assert create_res.data["payment_method"] == Appointment.PaymentMethod.PAY_AT_COUNTER
        appt_id = create_res.data["id"]

        # Patient cannot complete
        complete_url = reverse(
            "admin-appointments:admin-appointment-complete", kwargs={"id": appt_id}
        )
        self.client.force_authenticate(user=self.patient1)
        assert self.client.post(complete_url).status_code == status.HTTP_403_FORBIDDEN

        # Admin patches payment_status and completes
        self.client.force_authenticate(user=self.admin)
        patch_url = reverse("admin-appointments:admin-appointment-update", kwargs={"id": appt_id})
        patch_res = self.client.patch(patch_url, {"payment_status": "PAID"}, format="json")
        assert patch_res.status_code == status.HTTP_200_OK
        assert patch_res.data["payment_status"] == "PAID"

        # Protected field rejected in PATCH
        assert (
            self.client.patch(patch_url, {"status": "CANCELLED"}, format="json").status_code
            == status.HTTP_400_BAD_REQUEST
        )

        complete_res = self.client.post(complete_url)
        assert complete_res.status_code == status.HTTP_200_OK
        assert complete_res.data["status"] == Appointment.Status.COMPLETED
        assert complete_res.data["payment_status"] == "PAID"

        # Completed appointment cannot be cancelled and does not show as available
        cancel_url = reverse("appointments:appointment-cancel", kwargs={"id": appt_id})
        assert (
            self.client.post(cancel_url, {}, format="json").status_code
            == status.HTTP_400_BAD_REQUEST
        )
        avail = self.client.get(
            reverse("doctors:doctor-availability", kwargs={"id": self.doctor.id}),
            {"date": self.wednesday.isoformat()},
        )
        assert "10:00" not in [s["start_time"] for s in avail.data["available_slots"]]

    def test_list_endpoints_avoid_n_plus_one_queries(self):
        self.client.force_authenticate(user=self.admin)
        for idx, start_t in enumerate([(9, 0), (9, 30), (10, 0), (10, 30)]):
            end_m = start_t[1] + 30
            end_h = start_t[0] + (end_m // 60)
            end_m = end_m % 60
            Appointment.objects.create(
                patient=self.patient1 if idx % 2 == 0 else self.patient2,
                doctor=self.doctor,
                appointment_date=self.wednesday,
                start_time=time(*start_t),
                end_time=time(end_h, end_m),
                booking_source=Appointment.BookingSource.ADMIN_MANUAL,
                payment_method=Appointment.PaymentMethod.PAY_AT_COUNTER,
                consultation_fee_snapshot=self.doctor.consultation_fee,
                created_by=self.admin,
            )

        with CaptureQueriesContext(connection) as admin_queries:
            res = self.client.get(reverse("admin-appointments:admin-appointment-list-create"))
        assert res.status_code == status.HTTP_200_OK
        assert len(admin_queries) <= 2

        with CaptureQueriesContext(connection) as avail_queries:
            avail_res = self.client.get(
                reverse("doctors:doctor-availability", kwargs={"id": self.doctor.id}),
                {"date": self.wednesday.isoformat()},
            )
        assert avail_res.status_code == status.HTTP_200_OK
        assert len(avail_queries) <= 4
