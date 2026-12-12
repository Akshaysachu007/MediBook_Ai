"""Serializers for account registration, authentication, and current user."""

from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from apps.patients.models import PatientProfile

from .models import User


class PatientProfileSerializer(serializers.ModelSerializer):
    """Serializer for PatientProfile details."""

    class Meta:
        model = PatientProfile
        fields = ("id", "date_of_birth", "gender", "address", "created_at", "updated_at")
        read_only_fields = ("id", "created_at", "updated_at")


class UserSerializer(serializers.ModelSerializer):
    """Read-only serializer for authenticated user representation."""

    patient_profile = PatientProfileSerializer(read_only=True)

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "phone",
            "role",
            "is_active",
            "created_at",
            "updated_at",
            "patient_profile",
        )
        read_only_fields = fields


class RegisterSerializer(serializers.Serializer):
    """Input serializer for public patient registration."""

    email = serializers.EmailField(max_length=255)
    password = serializers.CharField(
        write_only=True, min_length=8, style={"input_type": "password"}
    )
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    date_of_birth = serializers.DateField(required=False, allow_null=True, default=None)
    gender = serializers.ChoiceField(
        choices=PatientProfile.Gender.choices,
        required=False,
        allow_blank=True,
        default="",
    )
    address = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_email(self, value: str) -> str:
        normalized = User.objects.normalize_email(value)
        if User.objects.filter(email=normalized).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return normalized

    def validate_password(self, value: str) -> str:
        validate_password(value)
        return value


class LoginSerializer(serializers.Serializer):
    """Input serializer for email/password login."""

    email = serializers.EmailField(max_length=255)
    password = serializers.CharField(write_only=True, style={"input_type": "password"})


class TokenRefreshInputSerializer(serializers.Serializer):
    """Optional input serializer for token refresh (supports cookie or body)."""

    refresh = serializers.CharField(required=False, allow_blank=False, write_only=True)


class LogoutSerializer(serializers.Serializer):
    """Optional input serializer for logout (supports cookie or body)."""

    refresh = serializers.CharField(required=False, allow_blank=False, write_only=True)


class PatientProfileUpdateSerializer(serializers.Serializer):
    """Explicitly permitted PatientProfile fields for PATCH /me/."""

    date_of_birth = serializers.DateField(required=False, allow_null=True)
    gender = serializers.ChoiceField(
        choices=PatientProfile.Gender.choices,
        required=False,
        allow_blank=True,
    )
    address = serializers.CharField(required=False, allow_blank=True)


class MeUpdateSerializer(serializers.Serializer):
    """
    Input serializer for PATCH /api/v1/auth/me/.

    Rejects unknown/disallowed fields such as role, is_staff, is_superuser,
    is_active, password, or id.
    """

    first_name = serializers.CharField(max_length=150, required=False)
    last_name = serializers.CharField(max_length=150, required=False)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    patient_profile = PatientProfileUpdateSerializer(required=False)

    def validate(self, attrs: dict) -> dict:
        disallowed = set(self.initial_data.keys()) - set(self.fields.keys())
        if disallowed:
            raise serializers.ValidationError(
                {field: "This field cannot be modified." for field in sorted(disallowed)}
            )
        return attrs
