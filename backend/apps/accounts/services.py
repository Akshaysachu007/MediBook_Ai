"""Service layer for account registration, authentication, and profile updates."""

import logging
from datetime import date
from typing import Any

from django.conf import settings
from django.contrib.auth import authenticate
from django.db import transaction
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.response import Response
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.patients.models import PatientProfile

from .models import User

logger = logging.getLogger(__name__)

ALLOWED_USER_UPDATE_FIELDS = ("first_name", "last_name", "phone")
ALLOWED_PATIENT_PROFILE_UPDATE_FIELDS = ("date_of_birth", "gender", "address")


def set_auth_cookies(
    response: Response,
    access_token: str,
    refresh_token: str | None = None,
) -> None:
    """Attach HTTP-only JWT access and refresh cookies to the response."""
    access_max_age = int(settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"].total_seconds())
    response.set_cookie(
        key=settings.JWT_AUTH_COOKIE,
        value=access_token,
        max_age=access_max_age,
        httponly=settings.JWT_AUTH_COOKIE_HTTP_ONLY,
        secure=settings.JWT_AUTH_COOKIE_SECURE,
        samesite=settings.JWT_AUTH_COOKIE_SAMESITE,
        path=settings.JWT_AUTH_COOKIE_PATH,
    )

    if refresh_token is not None:
        refresh_max_age = int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds())
        response.set_cookie(
            key=settings.JWT_AUTH_REFRESH_COOKIE,
            value=refresh_token,
            max_age=refresh_max_age,
            httponly=settings.JWT_AUTH_COOKIE_HTTP_ONLY,
            secure=settings.JWT_AUTH_COOKIE_SECURE,
            samesite=settings.JWT_AUTH_COOKIE_SAMESITE,
            path=settings.JWT_AUTH_COOKIE_PATH,
        )


def clear_auth_cookies(response: Response) -> None:
    """Delete JWT authentication cookies from the response."""
    for cookie_name in (settings.JWT_AUTH_COOKIE, settings.JWT_AUTH_REFRESH_COOKIE):
        response.delete_cookie(
            key=cookie_name,
            path=settings.JWT_AUTH_COOKIE_PATH,
            samesite=settings.JWT_AUTH_COOKIE_SAMESITE,
        )


@transaction.atomic
def register_patient(
    *,
    email: str,
    password: str,
    first_name: str,
    last_name: str,
    phone: str = "",
    date_of_birth: date | None = None,
    gender: str = "",
    address: str = "",
) -> User:
    """
    Atomically create a PATIENT user and their PatientProfile.

    Public registration always assigns the PATIENT role.
    """
    user = User.objects.create_user(
        email=email,
        password=password,
        first_name=first_name,
        last_name=last_name,
        phone=phone,
        role=User.Role.PATIENT,
    )
    PatientProfile.objects.create(
        user=user,
        date_of_birth=date_of_birth,
        gender=gender,
        address=address,
    )
    logger.info("Registered new patient account user_id=%s", user.id)
    return user


def authenticate_user(
    *,
    email: str,
    password: str,
    request: Any = None,
) -> tuple[User, dict[str, str]]:
    """
    Authenticate an active user by email and password and issue JWT tokens.

    Raises AuthenticationFailed without leaking whether the email exists.
    """
    normalized_email = User.objects.normalize_email(email)
    user = authenticate(request=request, username=normalized_email, password=password)
    if user is None:
        logger.warning("Failed login attempt")
        raise AuthenticationFailed("Invalid email or password.")

    refresh = RefreshToken.for_user(user)
    tokens = {
        "access": str(refresh.access_token),
        "refresh": str(refresh),
    }
    logger.info("User authenticated user_id=%s", user.id)
    return user, tokens


def refresh_auth_tokens(*, raw_refresh_token: str) -> dict[str, str]:
    """
    Validate and rotate a refresh token, blacklisting the previous token.
    """
    try:
        refresh = RefreshToken(raw_refresh_token)
        user_id = refresh.get("user_id")
        if not User.objects.filter(id=user_id, is_active=True).exists():
            raise AuthenticationFailed("User account is inactive or does not exist.")

        access_token = str(refresh.access_token)

        if settings.SIMPLE_JWT.get("ROTATE_REFRESH_TOKENS", False):
            if settings.SIMPLE_JWT.get("BLACKLIST_AFTER_ROTATION", False):
                refresh.blacklist()
            refresh.set_jti()
            refresh.set_exp()
            refresh.set_iat()

        return {
            "access": access_token,
            "refresh": str(refresh),
        }
    except TokenError as exc:
        raise AuthenticationFailed("Invalid or expired refresh token.") from exc


def logout_user(*, raw_refresh_token: str | None) -> None:
    """Blacklist the provided refresh token if valid."""
    if not raw_refresh_token:
        return
    try:
        token = RefreshToken(raw_refresh_token)
        token.blacklist()
    except TokenError:
        # Logout remains idempotent if token is already expired or blacklisted.
        logger.debug("Logout called with invalid or already-blacklisted refresh token.")


@transaction.atomic
def update_user_profile(
    *,
    user: User,
    user_data: dict[str, Any],
    profile_data: dict[str, Any] | None = None,
) -> User:
    """
    Update explicitly permitted user and patient profile fields atomically.
    """
    user_update_fields: list[str] = []
    for field in ALLOWED_USER_UPDATE_FIELDS:
        if field in user_data:
            setattr(user, field, user_data[field])
            user_update_fields.append(field)

    if user_update_fields:
        user_update_fields.append("updated_at")
        user.save(update_fields=user_update_fields)

    if profile_data and user.role == User.Role.PATIENT:
        profile, _ = PatientProfile.objects.get_or_create(user=user)
        profile_update_fields: list[str] = []
        for field in ALLOWED_PATIENT_PROFILE_UPDATE_FIELDS:
            if field in profile_data:
                setattr(profile, field, profile_data[field])
                profile_update_fields.append(field)
        if profile_update_fields:
            profile_update_fields.append("updated_at")
            profile.save(update_fields=profile_update_fields)

    return user
