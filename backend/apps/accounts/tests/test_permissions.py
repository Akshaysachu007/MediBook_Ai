"""Tests for role-based and object-level permissions."""

import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.services import register_patient


@pytest.mark.django_db
class TestPermissions:
    def setup_method(self):
        self.client = APIClient()
        self.patient_one = register_patient(
            email="p1@example.com",
            password="StrongPassword!123",
            first_name="Patient",
            last_name="One",
        )
        self.patient_two = register_patient(
            email="p2@example.com",
            password="StrongPassword!123",
            first_name="Patient",
            last_name="Two",
        )
        self.admin = User.objects.create_superuser(
            email="admin@example.com",
            password="AdminPassword!123",
            first_name="Clinic",
            last_name="Admin",
        )
        self.patient_list_url = reverse("patients:patient-list")

    def test_unauthenticated_access_rejected(self):
        assert self.client.get(reverse("accounts:me")).status_code == status.HTTP_401_UNAUTHORIZED
        assert self.client.get(self.patient_list_url).status_code == status.HTTP_401_UNAUTHORIZED

    def test_patient_cannot_access_admin_endpoint(self):
        self.client.force_authenticate(user=self.patient_one)
        response = self.client.get(self.patient_list_url)
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_admin_can_access_admin_endpoint(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.get(self.patient_list_url)
        assert response.status_code == status.HTTP_200_OK
        assert response.data["count"] == 2

    def test_patient_cannot_access_other_patient_profile(self):
        self.client.force_authenticate(user=self.patient_one)
        other_url = reverse(
            "patients:patient-detail", kwargs={"id": self.patient_two.patient_profile.id}
        )
        assert self.client.get(other_url).status_code == status.HTTP_403_FORBIDDEN

    def test_patient_can_access_own_profile(self):
        self.client.force_authenticate(user=self.patient_one)
        own_url = reverse(
            "patients:patient-detail", kwargs={"id": self.patient_one.patient_profile.id}
        )
        response = self.client.get(own_url)
        assert response.status_code == status.HTTP_200_OK
        assert response.data["email"] == "p1@example.com"
