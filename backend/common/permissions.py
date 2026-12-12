"""Reusable DRF permission classes for MediBook AI."""

from typing import Any

from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView


class IsAdmin(BasePermission):
    """Allow access only to authenticated users with the ADMIN role."""

    message = "Administrator privileges are required."

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and getattr(user, "role", None) == "ADMIN")


class IsPatient(BasePermission):
    """Allow access only to authenticated users with the PATIENT role."""

    message = "Patient privileges are required."

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and getattr(user, "role", None) == "PATIENT")


class IsOwner(BasePermission):
    """Allow access only to the owner of the target object."""

    message = "You do not have permission to access this resource."

    def has_object_permission(self, request: Request, view: APIView, obj: Any) -> bool:
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if obj == user:
            return True
        if hasattr(obj, "user_id"):
            return obj.user_id == user.id
        if hasattr(obj, "user"):
            return obj.user == user
        if hasattr(obj, "patient_id"):
            return obj.patient_id == user.id
        if hasattr(obj, "patient"):
            return obj.patient == user
        return False
