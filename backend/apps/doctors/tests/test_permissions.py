"""Permission tests for doctor and schedule endpoints."""

from datetime import time
from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.services import register_patient
from apps.doctors.models import Doctor, DoctorSchedule


@pytest.mark.django_db
class TestDoctorAndSchedulePermissions:
    def setup_method(self):
        self.client = APIClient()
        self.admin = User.objects.create_superuser(
            email="docadmin@example.com",
            password="AdminPassword!123",
            first_name="Clinic",
            last_name="Admin",
        )
        self.patient = register_patient(
            email="docpatient@example.com",
            password="PatientPassword!123",
            first_name="Test",
            last_name="Patient",
        )
        self.doctor = Doctor.objects.create(
            full_name="Dr. Neha Kapoor",
            specialization="Pediatrics",
            qualification="MD (Pediatrics)",
            experience_years=7,
            consultation_fee=Decimal("550.00"),
        )
        self.schedule = DoctorSchedule.objects.create(
            doctor=self.doctor,
            weekday=DoctorSchedule.Weekday.MONDAY,
            start_time=time(9, 0),
            end_time=time(13, 0),
            slot_duration_minutes=30,
        )
        self.doctor_payload = {
            "full_name": "Dr. New Doctor",
            "specialization": "Neurology",
            "qualification": "DM",
            "experience_years": 9,
            "consultation_fee": "1200.00",
        }
        self.schedule_payload = {
            "weekday": 2,
            "start_time": "10:00:00",
            "end_time": "14:00:00",
            "slot_duration_minutes": 30,
        }

    def test_anonymous_cannot_create_update_or_delete_doctor(self):
        list_url = reverse("doctors:doctor-list-create")
        detail_url = reverse("doctors:doctor-detail", kwargs={"id": self.doctor.id})

        assert (
            self.client.post(list_url, self.doctor_payload, format="json").status_code
            == status.HTTP_401_UNAUTHORIZED
        )
        assert (
            self.client.patch(detail_url, {"full_name": "X"}, format="json").status_code
            == status.HTTP_401_UNAUTHORIZED
        )
        assert self.client.delete(detail_url).status_code == status.HTTP_401_UNAUTHORIZED

    def test_patient_cannot_create_update_or_delete_doctor(self):
        self.client.force_authenticate(user=self.patient)
        list_url = reverse("doctors:doctor-list-create")
        detail_url = reverse("doctors:doctor-detail", kwargs={"id": self.doctor.id})

        assert (
            self.client.post(list_url, self.doctor_payload, format="json").status_code
            == status.HTTP_403_FORBIDDEN
        )
        assert (
            self.client.patch(detail_url, {"full_name": "X"}, format="json").status_code
            == status.HTTP_403_FORBIDDEN
        )
        assert self.client.delete(detail_url).status_code == status.HTTP_403_FORBIDDEN

    def test_admin_can_create_doctor(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            reverse("doctors:doctor-list-create"),
            self.doctor_payload,
            format="json",
        )
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["full_name"] == "Dr. New Doctor"

    def test_anonymous_and_patient_cannot_manage_schedules(self):
        create_url = reverse("doctors:doctor-schedules", kwargs={"id": self.doctor.id})
        detail_url = reverse("schedules:schedule-detail", kwargs={"id": self.schedule.id})

        assert (
            self.client.post(create_url, self.schedule_payload, format="json").status_code
            == status.HTTP_401_UNAUTHORIZED
        )
        assert (
            self.client.patch(detail_url, {"slot_duration_minutes": 20}, format="json").status_code
            == status.HTTP_401_UNAUTHORIZED
        )
        assert self.client.delete(detail_url).status_code == status.HTTP_401_UNAUTHORIZED

        self.client.force_authenticate(user=self.patient)
        assert (
            self.client.post(create_url, self.schedule_payload, format="json").status_code
            == status.HTTP_403_FORBIDDEN
        )
        assert (
            self.client.patch(detail_url, {"slot_duration_minutes": 20}, format="json").status_code
            == status.HTTP_403_FORBIDDEN
        )
        assert self.client.delete(detail_url).status_code == status.HTTP_403_FORBIDDEN

    def test_admin_can_manage_schedules(self):
        self.client.force_authenticate(user=self.admin)
        create_url = reverse("doctors:doctor-schedules", kwargs={"id": self.doctor.id})
        create_res = self.client.post(create_url, self.schedule_payload, format="json")
        assert create_res.status_code == status.HTTP_201_CREATED

        detail_url = reverse("schedules:schedule-detail", kwargs={"id": create_res.data["id"]})
        patch_res = self.client.patch(detail_url, {"slot_duration_minutes": 20}, format="json")
        assert patch_res.status_code == status.HTTP_200_OK
        assert patch_res.data["slot_duration_minutes"] == 20

        del_res = self.client.delete(detail_url)
        assert del_res.status_code == status.HTTP_200_OK
