"""Serializers for PatientProfile endpoints."""

from rest_framework import serializers

from apps.patients.models import PatientProfile


class PatientRecordSerializer(serializers.ModelSerializer):
    """Serializer for patient profile with basic user identity fields."""

    user_id = serializers.UUIDField(source="user.id", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    first_name = serializers.CharField(source="user.first_name", read_only=True)
    last_name = serializers.CharField(source="user.last_name", read_only=True)
    phone = serializers.CharField(source="user.phone", read_only=True)
    is_active = serializers.BooleanField(source="user.is_active", read_only=True)

    class Meta:
        model = PatientProfile
        fields = (
            "id",
            "user_id",
            "email",
            "first_name",
            "last_name",
            "phone",
            "is_active",
            "date_of_birth",
            "gender",
            "address",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields
