"""Tests for /api/v1/auth/me/ endpoint."""

import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.services import register_patient


@pytest.mark.django_db
class TestMeEndpoint:
    def setup_method(self):
        self.client = APIClient()
        self.url = reverse("accounts:me")
        self.patient = register_patient(
            email="me@example.com",
            password="StrongPassword!123",
            first_name="Meera",
            last_name="Rao",
            phone="+911234567890",
        )

    def test_get_me_returns_current_user(self):
        self.client.force_authenticate(user=self.patient)
        response = self.client.get(self.url)
        assert response.status_code == status.HTTP_200_OK
        assert response.data["email"] == "me@example.com"
        assert response.data["role"] == User.Role.PATIENT
        assert "patient_profile" in response.data

    def test_patch_me_updates_allowed_fields(self):
        self.client.force_authenticate(user=self.patient)
        payload = {
            "first_name": "Meera Updated",
            "phone": "+919999999999",
            "patient_profile": {
                "gender": "FEMALE",
                "address": "12 MG Road, Bengaluru",
            },
        }
        response = self.client.patch(self.url, payload, format="json")
        assert response.status_code == status.HTTP_200_OK
        assert response.data["first_name"] == "Meera Updated"
        assert response.data["phone"] == "+919999999999"
        assert response.data["patient_profile"]["gender"] == "FEMALE"
        assert response.data["patient_profile"]["address"] == "12 MG Road, Bengaluru"

    @pytest.mark.parametrize(
        "forbidden_payload",
        [
            {"role": "ADMIN"},
            {"is_staff": True},
            {"is_superuser": True},
            {"is_active": False},
            {"password": "NewPassword!123"},
            {"id": "00000000-0000-0000-0000-000000000000"},
        ],
    )
    def test_patch_me_rejects_restricted_fields(self, forbidden_payload):
        self.client.force_authenticate(user=self.patient)
        response = self.client.patch(self.url, forbidden_payload, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        self.patient.refresh_from_db()
        assert self.patient.role == User.Role.PATIENT
        assert self.patient.is_staff is False
        assert self.patient.is_superuser is False
        assert self.patient.is_active is True
