"""Shared utility functions for MediBook AI."""

from rest_framework.request import Request


def get_client_ip(request: Request) -> str:
    """Extract client IP address from request headers or remote address."""
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded_for:
        return x_forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")
