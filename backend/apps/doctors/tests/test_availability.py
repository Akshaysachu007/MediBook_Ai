"""Tests for doctor availability slot-generation endpoint and timezone handling."""

from datetime import date, time, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.doctors.models import Doctor, DoctorSchedule


def _next_weekday(from_date: date, target_weekday: int) -> date:
    """Return the next date on or after from_date matching target_weekday (0..6)."""
    days_ahead = (target_weekday - from_date.weekday()) % 7
    return from_date + timedelta(days=days_ahead)


@pytest.mark.django_db
class TestDoctorAvailability:
    def setup_method(self):
        self.client = APIClient()
        self.doctor = Doctor.objects.create(
            full_name="Dr. Kavita Joshi",
            specialization="ENT",
            qualification="MS (ENT)",
            experience_years=11,
            consultation_fee=Decimal("650.00"),
            is_active=True,
        )
        self.url = reverse("doctors:doctor-availability", kwargs={"id": self.doctor.id})

    def test_generates_candidate_slots_excluding_break_and_inactive_schedules(self):
        # Active Monday schedule: 09:00-12:00, 30-min slots, break 10:00-11:00
        DoctorSchedule.objects.create(
            doctor=self.doctor,
            weekday=DoctorSchedule.Weekday.MONDAY,
            start_time=time(9, 0),
            end_time=time(12, 0),
            slot_duration_minutes=30,
            break_start=time(10, 0),
            break_end=time(11, 0),
            is_active=True,
        )
        # Inactive Monday schedule must be ignored
        DoctorSchedule.objects.create(
            doctor=self.doctor,
            weekday=DoctorSchedule.Weekday.MONDAY,
            start_time=time(14, 0),
            end_time=time(16, 0),
            slot_duration_minutes=30,
            is_active=False,
        )

        target_monday = _next_weekday(timezone.localdate(), DoctorSchedule.Weekday.MONDAY)
        response = self.client.get(self.url, {"date": target_monday.isoformat()})

        assert response.status_code == status.HTTP_200_OK
        assert response.data["availability_type"] == "schedule_candidates"
        assert response.data["timezone"] == "Asia/Kolkata"
        assert response.data["candidate_slots"] == [
            {"start_time": "09:00", "end_time": "09:30"},
            {"start_time": "09:30", "end_time": "10:00"},
            {"start_time": "11:00", "end_time": "11:30"},
            {"start_time": "11:30", "end_time": "12:00"},
        ]

    def test_missing_schedule_for_weekday_returns_empty_slots(self):
        target_sunday = _next_weekday(timezone.localdate(), DoctorSchedule.Weekday.SUNDAY)
        response = self.client.get(self.url, {"date": target_sunday.isoformat()})
        assert response.status_code == status.HTTP_200_OK
        assert response.data["candidate_slots"] == []

    def test_inactive_doctor_returns_404(self):
        self.doctor.is_active = False
        self.doctor.save(update_fields=["is_active"])
        target_date = timezone.localdate().isoformat()
        response = self.client.get(self.url, {"date": target_date})
        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_invalid_or_missing_date_returns_400(self):
        assert self.client.get(self.url).status_code == status.HTTP_400_BAD_REQUEST
        assert (
            self.client.get(self.url, {"date": "15-12-2026"}).status_code
            == status.HTTP_400_BAD_REQUEST
        )

    def test_past_date_rejected_using_clinic_timezone(self):
        yesterday = (timezone.localdate() - timedelta(days=1)).isoformat()
        response = self.client.get(self.url, {"date": yesterday})
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_timezone_localdate_boundary_allows_clinic_today(self):
        # Simulate clinic localdate() being 2026-12-21 (Monday)
        mocked_today = date(2026, 12, 21)
        DoctorSchedule.objects.create(
            doctor=self.doctor,
            weekday=mocked_today.weekday(),
            start_time=time(10, 0),
            end_time=time(11, 0),
            slot_duration_minutes=30,
        )
        with patch("apps.doctors.services.timezone.localdate", return_value=mocked_today):
            ok_res = self.client.get(self.url, {"date": "2026-12-21"})
            past_res = self.client.get(self.url, {"date": "2026-12-20"})

        assert ok_res.status_code == status.HTTP_200_OK
        assert len(ok_res.data["candidate_slots"]) == 2
        assert past_res.status_code == status.HTTP_400_BAD_REQUEST
