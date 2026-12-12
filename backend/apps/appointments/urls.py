"""URL routing for patient and admin appointment endpoints."""

from django.urls import path

from .views import (
    AdminAppointmentCompleteView,
    AdminAppointmentListCreateView,
    AdminAppointmentUpdateView,
    AppointmentCancelView,
    AppointmentDetailView,
    MyAppointmentListView,
    PatientAppointmentCreateView,
)

app_name = "appointments"

appointment_urlpatterns = [
    path("", PatientAppointmentCreateView.as_view(), name="appointment-create"),
    path("my/", MyAppointmentListView.as_view(), name="my-appointments"),
    path("<uuid:id>/", AppointmentDetailView.as_view(), name="appointment-detail"),
    path("<uuid:id>/cancel/", AppointmentCancelView.as_view(), name="appointment-cancel"),
]

admin_appointment_urlpatterns = [
    path("", AdminAppointmentListCreateView.as_view(), name="admin-appointment-list-create"),
    path("<uuid:id>/", AdminAppointmentUpdateView.as_view(), name="admin-appointment-update"),
    path(
        "<uuid:id>/complete/",
        AdminAppointmentCompleteView.as_view(),
        name="admin-appointment-complete",
    ),
]
