"""Tests for the custom User model and UserManager."""

import uuid

import pytest
from django.db import IntegrityError

from apps.accounts.models import User


@pytest.mark.django_db
class TestUserModel:
    def test_create_patient_user(self):
        user = User.objects.create_user(
            email="patient@example.com",
            password="StrongPassword123!",
            first_name="Asha",
            last_name="Verma",
        )
        assert isinstance(user.id, uuid.UUID)
        assert user.email == "patient@example.com"
        assert user.role == User.Role.PATIENT
        assert user.is_active is True
        assert user.is_staff is False
        assert user.is_superuser is False
        assert user.password != "StrongPassword123!"
        assert user.check_password("StrongPassword123!") is True

    def test_create_superuser_admin(self):
        admin = User.objects.create_superuser(
            email="admin@example.com",
            password="AdminPassword123!",
            first_name="Clinic",
            last_name="Admin",
        )
        assert admin.role == User.Role.ADMIN
        assert admin.is_staff is True
        assert admin.is_superuser is True
        assert admin.is_active is True

    def test_email_normalization(self):
        user = User.objects.create_user(
            email="  Alice.Smith@Example.COM  ",
            password="StrongPassword123!",
            first_name="Alice",
            last_name="Smith",
        )
        assert user.email == "alice.smith@example.com"

    def test_duplicate_email_rejected(self):
        User.objects.create_user(
            email="dup@example.com",
            password="StrongPassword123!",
            first_name="First",
            last_name="User",
        )
        with pytest.raises(IntegrityError):
            User.objects.create_user(
                email="DUP@example.com",
                password="StrongPassword123!",
                first_name="Second",
                last_name="User",
            )

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"is_staff": False},
            {"is_superuser": False},
            {"role": User.Role.PATIENT},
            {"password": ""},
        ],
    )
    def test_invalid_superuser_configuration(self, kwargs):
        base = {
            "email": "badadmin@example.com",
            "password": "AdminPassword123!",
            "first_name": "Bad",
            "last_name": "Admin",
        }
        base.update(kwargs)
        with pytest.raises(ValueError):
            User.objects.create_superuser(**base)
