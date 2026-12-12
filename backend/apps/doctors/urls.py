"""URL routing for doctor, schedule, and availability endpoints."""

from django.urls import path

from .views import (
    DoctorAvailabilityView,
    DoctorDetailView,
    DoctorListCreateView,
    DoctorScheduleListCreateView,
    ScheduleDetailView,
)

app_name = "doctors"

doctor_urlpatterns = [
    path("", DoctorListCreateView.as_view(), name="doctor-list-create"),
    path("<uuid:id>/", DoctorDetailView.as_view(), name="doctor-detail"),
    path("<uuid:id>/schedules/", DoctorScheduleListCreateView.as_view(), name="doctor-schedules"),
    path("<uuid:id>/availability/", DoctorAvailabilityView.as_view(), name="doctor-availability"),
]

schedule_urlpatterns = [
    path("<uuid:id>/", ScheduleDetailView.as_view(), name="schedule-detail"),
]
