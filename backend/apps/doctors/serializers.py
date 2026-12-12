"""Serializers for Doctor, DoctorSchedule, and Availability APIs."""

from decimal import Decimal

from rest_framework import serializers

from .models import Doctor, DoctorSchedule


class DoctorSerializer(serializers.ModelSerializer):
    """Read serializer for Doctor records."""

    class Meta:
        model = Doctor
        fields = (
            "id",
            "full_name",
            "specialization",
            "qualification",
            "experience_years",
            "bio",
            "consultation_fee",
            "profile_image",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class DoctorWriteSerializer(serializers.ModelSerializer):
    """Input serializer for creating and updating Doctor records."""

    experience_years = serializers.IntegerField(min_value=0, max_value=80)
    consultation_fee = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.00"),
    )

    class Meta:
        model = Doctor
        fields = (
            "full_name",
            "specialization",
            "qualification",
            "experience_years",
            "bio",
            "consultation_fee",
            "profile_image",
            "is_active",
        )


class DoctorScheduleSerializer(serializers.ModelSerializer):
    """Read serializer for DoctorSchedule records."""

    doctor_id = serializers.UUIDField(source="doctor.id", read_only=True)
    weekday_display = serializers.CharField(source="get_weekday_display", read_only=True)

    class Meta:
        model = DoctorSchedule
        fields = (
            "id",
            "doctor_id",
            "weekday",
            "weekday_display",
            "start_time",
            "end_time",
            "slot_duration_minutes",
            "break_start",
            "break_end",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class DoctorScheduleWriteSerializer(serializers.ModelSerializer):
    """
    Input serializer for creating and updating DoctorSchedule records.

    Doctor association is always taken from the URL (for creation) or existing record.
    """

    class Meta:
        model = DoctorSchedule
        fields = (
            "weekday",
            "start_time",
            "end_time",
            "slot_duration_minutes",
            "break_start",
            "break_end",
            "is_active",
        )


class CandidateSlotSerializer(serializers.Serializer):
    """Output serializer for a single candidate appointment slot."""

    start_time = serializers.CharField()
    end_time = serializers.CharField()


class DoctorAvailabilitySerializer(serializers.Serializer):
    """Output serializer for doctor date availability."""

    doctor_id = serializers.UUIDField()
    date = serializers.DateField()
    weekday = serializers.IntegerField()
    timezone = serializers.CharField()
    availability_type = serializers.CharField()
    note = serializers.CharField()
    candidate_slots = CandidateSlotSerializer(many=True)
