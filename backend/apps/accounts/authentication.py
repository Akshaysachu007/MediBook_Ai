"""Custom JWT authentication supporting HTTP-only cookies with CSRF protection."""

from django.conf import settings
from rest_framework import exceptions
from rest_framework.authentication import CSRFCheck
from rest_framework.request import Request
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.tokens import Token


def _enforce_csrf(request: Request) -> None:
    """Enforce Django CSRF validation for cookie-authenticated requests."""
    check = CSRFCheck(lambda req: None)
    check.process_request(request)
    reason = check.process_view(request, None, (), {})
    if reason:
        raise exceptions.PermissionDenied(f"CSRF Failed: {reason}")


class CookieJWTAuthentication(JWTAuthentication):
    """
    Authenticate using Authorization Bearer header or HTTP-only access cookie.

    When authenticating via cookie, CSRF protection is enforced.
    """

    def authenticate(self, request: Request) -> tuple[object, Token] | None:
        header = self.get_header(request)
        if header is not None:
            raw_token = self.get_raw_token(header)
            if raw_token is None:
                return None
            validated_token = self.get_validated_token(raw_token)
            return self.get_user(validated_token), validated_token

        raw_cookie = request.COOKIES.get(settings.JWT_AUTH_COOKIE)
        if not raw_cookie:
            return None

        validated_token = self.get_validated_token(raw_cookie.encode("utf-8"))
        _enforce_csrf(request)
        return self.get_user(validated_token), validated_token
