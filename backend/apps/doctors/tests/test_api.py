"""API tests for doctor and schedule endpoints, filtering, pagination, and query counts."""

import uuid
from datetime import time
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.doctors.models import Doctor, DoctorSchedule


@pytest.mark.django_db
class TestDoctorAndScheduleAPIs:
    def setup_method(self):
        self.client = APIClient()
        self.admin = User.objects.create_superuser(
            email="apiadmin@example.com",
            password="AdminPassword!123",
            first_name="API",
            last_name="Admin",
        )
        self.active_doc = Doctor.objects.create(
            full_name="Dr. Aarav Sen",
            specialization="Cardiology",
            qualification="MD, DM",
            experience_years=15,
            consultation_fee=Decimal("1000.00"),
            is_active=True,
        )
        self.inactive_doc = Doctor.objects.create(
            full_name="Dr. Inactive One",
            specialization="Cardiology",
            qualification="MBBS",
            experience_years=5,
            consultation_fee=Decimal("400.00"),
            is_active=False,
        )

    def test_public_listing_shows_only_active_doctors(self):
        response = self.client.get(reverse("doctors:doctor-list-create"))
        assert response.status_code == status.HTTP_200_OK
        assert response.data["count"] == 1
        assert response.data["results"][0]["id"] == str(self.active_doc.id)

    def test_admin_listing_can_view_all_and_filter_inactive(self):
        self.client.force_authenticate(user=self.admin)
        all_res = self.client.get(reverse("doctors:doctor-list-create"))
        assert all_res.status_code == status.HTTP_200_OK
        assert all_res.data["count"] == 2

        inactive_res = self.client.get(
            reverse("doctors:doctor-list-create"), {"is_active": "false"}
        )
        assert inactive_res.status_code == status.HTTP_200_OK
        assert inactive_res.data["count"] == 1
        assert inactive_res.data["results"][0]["id"] == str(self.inactive_doc.id)

    def test_search_and_specialization_filtering(self):
        Doctor.objects.create(
            full_name="Dr. Meera Iyer",
            specialization="Dermatology",
            qualification="MD",
            experience_years=6,
            consultation_fee=Decimal("600.00"),
        )
        spec_res = self.client.get(
            reverse("doctors:doctor-list-create"), {"specialization": "dermatology"}
        )
        assert spec_res.status_code == status.HTTP_200_OK
        assert spec_res.data["count"] == 1

        search_res = self.client.get(reverse("doctors:doctor-list-create"), {"search": "Aarav"})
        assert search_res.status_code == status.HTTP_200_OK
        assert search_res.data["count"] == 1

    def test_public_doctor_detail_hides_inactive_doctor(self):
        active_url = reverse("doctors:doctor-detail", kwargs={"id": self.active_doc.id})
        inactive_url = reverse("doctors:doctor-detail", kwargs={"id": self.inactive_doc.id})

        assert self.client.get(active_url).status_code == status.HTTP_200_OK
        assert self.client.get(inactive_url).status_code == status.HTTP_404_NOT_FOUND

    def test_admin_delete_deactivates_doctor_softly(self):
        self.client.force_authenticate(user=self.admin)
        url = reverse("doctors:doctor-detail", kwargs={"id": self.active_doc.id})
        response = self.client.delete(url)

        assert response.status_code == status.HTTP_200_OK
        self.active_doc.refresh_from_db()
        assert self.active_doc.is_active is False

    def test_missing_doctor_returns_404(self):
        missing_id = uuid.uuid4()
        assert (
            self.client.get(reverse("doctors:doctor-detail", kwargs={"id": missing_id})).status_code
            == status.HTTP_404_NOT_FOUND
        )

    def test_public_schedule_listing_excludes_inactive_schedules_and_inactive_doctors(self):
        DoctorSchedule.objects.create(
            doctor=self.active_doc,
            weekday=0,
            start_time=time(9, 0),
            end_time=time(12, 0),
            slot_duration_minutes=30,
            is_active=True,
        )
        DoctorSchedule.objects.create(
            doctor=self.active_doc,
            weekday=1,
            start_time=time(9, 0),
            end_time=time(12, 0),
            slot_duration_minutes=30,
            is_active=False,
        )
        res = self.client.get(
            reverse("doctors:doctor-schedules", kwargs={"id": self.active_doc.id})
        )
        assert res.status_code == status.HTTP_200_OK
        assert len(res.data) == 1

        inactive_res = self.client.get(
            reverse("doctors:doctor-schedules", kwargs={"id": self.inactive_doc.id})
        )
        assert inactive_res.status_code == status.HTTP_404_NOT_FOUND

    def test_schedule_create_ignores_body_doctor_and_validates_overlap(self):
        self.client.force_authenticate(user=self.admin)
        url = reverse("doctors:doctor-schedules", kwargs={"id": self.active_doc.id})
        payload = {
            "doctor": str(self.inactive_doc.id),  # must be ignored
            "weekday": 0,
            "start_time": "09:00:00",
            "end_time": "12:00:00",
            "slot_duration_minutes": 30,
        }
        res = self.client.post(url, payload, format="json")
        assert res.status_code == status.HTTP_201_CREATED
        assert res.data["doctor_id"] == str(self.active_doc.id)

        # Overlapping create must return 400
        overlap_res = self.client.post(
            url,
            {
                "weekday": 0,
                "start_time": "11:00:00",
                "end_time": "14:00:00",
                "slot_duration_minutes": 30,
            },
            format="json",
        )
        assert overlap_res.status_code == status.HTTP_400_BAD_REQUEST

    def test_schedule_soft_delete(self):
        schedule = DoctorSchedule.objects.create(
            doctor=self.active_doc,
            weekday=4,
            start_time=time(10, 0),
            end_time=time(13, 0),
            slot_duration_minutes=30,
        )
        self.client.force_authenticate(user=self.admin)
        url = reverse("schedules:schedule-detail", kwargs={"id": schedule.id})
        res = self.client.delete(url)
        assert res.status_code == status.HTTP_200_OK
        schedule.refresh_from_db()
        assert schedule.is_active is False

    def test_doctor_listing_pagination_and_query_count(self):
        for i in range(24):
            Doctor.objects.create(
                full_name=f"Dr. Paginated {i:02d}",
                specialization="General Medicine",
                qualification="MBBS",
                experience_years=4,
                consultation_fee=Decimal("300.00"),
            )

        url = reverse("doctors:doctor-list-create")
        with CaptureQueriesContext(connection) as queries:
            res = self.client.get(url)

        assert res.status_code == status.HTTP_200_OK
        assert res.data["count"] == 25
        assert len(res.data["results"]) == 20
        assert len(queries) <= 2
