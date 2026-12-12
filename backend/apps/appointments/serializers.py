"""Serializers for Appointment APIs."""

from rest_framework import serializers

from .models import Appointment


class AppointmentSerializer(serializers.ModelSerializer):
    """Read serializer for Appointment records."""

    patient_id = serializers.UUIDField(source="patient.id", read_only=True)
    patient_email = serializers.EmailField(source="patient.email", read_only=True)
    patient_name = serializers.SerializerMethodField()
    doctor_id = serializers.UUIDField(source="doctor.id", read_only=True)
    doctor_name = serializers.CharField(source="doctor.full_name", read_only=True)
    doctor_specialization = serializers.CharField(source="doctor.specialization", read_only=True)

    class Meta:
        model = Appointment
        fields = (
            "id",
            "patient_id",
            "patient_email",
            "patient_name",
            "doctor_id",
            "doctor_name",
            "doctor_specialization",
            "appointment_date",
            "start_time",
            "end_time",
            "status",
            "booking_source",
            "payment_method",
            "payment_status",
            "consultation_fee_snapshot",
            "patient_note",
            "created_by",
            "cancelled_at",
            "cancellation_reason",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_patient_name(self, obj: Appointment) -> str:
        return obj.patient.get_full_name()


class PatientAppointmentCreateSerializer(serializers.Serializer):
    """Input serializer for patient appointment booking (rejects patient or admin fields)."""

    doctor = serializers.UUIDField()
    appointment_date = serializers.DateField()
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()
    payment_method = serializers.ChoiceField(choices=Appointment.PaymentMethod.choices)
    booking_source = serializers.ChoiceField(
        choices=[
            Appointment.BookingSource.PATIENT_MANUAL,
            Appointment.BookingSource.PATIENT_AI,
        ],
        required=False,
        default=Appointment.BookingSource.PATIENT_MANUAL,
    )
    patient_note = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs: dict) -> dict:
        disallowed = set(self.initial_data.keys()) - set(self.fields.keys())
        if disallowed:
            raise serializers.ValidationError(
                {field: "This field is not allowed." for field in sorted(disallowed)}
            )
        return attrs


class AdminAppointmentCreateSerializer(serializers.Serializer):
    """Input serializer for admin appointment booking (always PAY_AT_COUNTER)."""

    patient = serializers.UUIDField()
    doctor = serializers.UUIDField()
    appointment_date = serializers.DateField()
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()
    booking_source = serializers.ChoiceField(
        choices=[
            Appointment.BookingSource.ADMIN_MANUAL,
            Appointment.BookingSource.ADMIN_AI,
        ],
        required=False,
        default=Appointment.BookingSource.ADMIN_MANUAL,
    )
    patient_note = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs: dict) -> dict:
        disallowed = set(self.initial_data.keys()) - set(self.fields.keys())
        if disallowed:
            raise serializers.ValidationError(
                {field: "This field is not allowed." for field in sorted(disallowed)}
            )
        return attrs


class AdminAppointmentUpdateSerializer(serializers.Serializer):
    """Input serializer for PATCH /api/v1/admin/appointments/{id}/."""

    patient_note = serializers.CharField(required=False, allow_blank=True)
    payment_status = serializers.ChoiceField(
        choices=Appointment.PaymentStatus.choices,
        required=False,
    )

    def validate(self, attrs: dict) -> dict:
        disallowed = set(self.initial_data.keys()) - set(self.fields.keys())
        if disallowed:
            raise serializers.ValidationError(
                {field: "This field cannot be modified." for field in sorted(disallowed)}
            )
        return attrs


class AppointmentCancelSerializer(serializers.Serializer):
    """Optional input serializer for appointment cancellation."""

    cancellation_reason = serializers.CharField(required=False, allow_blank=True, default="")
