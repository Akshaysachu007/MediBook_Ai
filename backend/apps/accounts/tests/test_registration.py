"""Tests for patient registration endpoint and atomic service behavior."""

from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.services import register_patient
from apps.patients.models import PatientProfile


@pytest.mark.django_db
class TestRegistration:
    def setup_method(self):
        cache.clear()
        self.client = APIClient()
        self.url = reverse("accounts:register")

    def test_successful_registration_creates_patient_and_profile(self):
        payload = {
            "email": "NewPatient@Example.com",
            "password": "SecurePassword!99",
            "first_name": "Rohan",
            "last_name": "Mehta",
            "phone": "+919876543210",
            "gender": "MALE",
        }
        response = self.client.post(self.url, payload, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["email"] == "newpatient@example.com"
        assert response.data["role"] == User.Role.PATIENT
        assert "password" not in response.data
        assert response.data["patient_profile"]["gender"] == "MALE"

        user = User.objects.get(email="newpatient@example.com")
        assert user.role == User.Role.PATIENT
        assert hasattr(user, "patient_profile")

    def test_duplicate_registration_rejected(self):
        User.objects.create_user(
            email="existing@example.com",
            password="SecurePassword!99",
            first_name="Existing",
            last_name="User",
        )
        payload = {
            "email": "EXISTING@example.com",
            "password": "SecurePassword!99",
            "first_name": "Dup",
            "last_name": "User",
        }
        response = self.client.post(self.url, payload, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "errors" in response.data

    def test_invalid_email_rejected(self):
        payload = {
            "email": "not-an-email",
            "password": "SecurePassword!99",
            "first_name": "Test",
            "last_name": "User",
        }
        response = self.client.post(self.url, payload, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_weak_password_rejected(self):
        payload = {
            "email": "weak@example.com",
            "password": "password",
            "first_name": "Test",
            "last_name": "User",
        }
        response = self.client.post(self.url, payload, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_attempted_admin_role_in_registration_creates_patient(self):
        payload = {
            "email": "hacker@example.com",
            "password": "SecurePassword!99",
            "first_name": "Role",
            "last_name": "Tester",
            "role": "ADMIN",
        }
        response = self.client.post(self.url, payload, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["role"] == User.Role.PATIENT
        assert User.objects.get(email="hacker@example.com").role == User.Role.PATIENT

    def test_transaction_rollback_on_profile_failure(self):
        with patch.object(PatientProfile.objects, "create", side_effect=RuntimeError("DB error")):
            with pytest.raises(RuntimeError):
                register_patient(
                    email="rollback@example.com",
                    password="SecurePassword!99",
                    first_name="Roll",
                    last_name="Back",
                )

        assert not User.objects.filter(email="rollback@example.com").exists()
        assert not PatientProfile.objects.exists()
