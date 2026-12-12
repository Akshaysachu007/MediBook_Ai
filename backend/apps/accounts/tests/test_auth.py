"""Tests for JWT login, refresh rotation, logout blacklisting, and CSRF cookie flow."""

from datetime import timedelta

import pytest
from django.conf import settings
from django.core.cache import cache
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.accounts.models import User


@pytest.mark.django_db
class TestAuthentication:
    def setup_method(self):
        cache.clear()
        self.client = APIClient()
        self.login_url = reverse("accounts:login")
        self.logout_url = reverse("accounts:logout")
        self.refresh_url = reverse("accounts:token-refresh")
        self.me_url = reverse("accounts:me")
        self.user = User.objects.create_user(
            email="patient@example.com",
            password="ValidPassword!123",
            first_name="Priya",
            last_name="Nair",
        )

    def test_valid_login_issues_http_only_cookies(self):
        response = self.client.post(
            self.login_url,
            {"email": "PATIENT@example.com", "password": "ValidPassword!123"},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data["user"]["email"] == "patient@example.com"
        assert "access" in response.data
        assert settings.JWT_AUTH_COOKIE in response.cookies
        assert settings.JWT_AUTH_REFRESH_COOKIE in response.cookies
        assert response.cookies[settings.JWT_AUTH_COOKIE]["httponly"] is True
        assert response.cookies[settings.JWT_AUTH_REFRESH_COOKIE]["httponly"] is True

    def test_invalid_login_does_not_leak_account_existence(self):
        wrong_pw = self.client.post(
            self.login_url,
            {"email": "patient@example.com", "password": "WrongPassword!"},
            format="json",
        )
        unknown_email = self.client.post(
            self.login_url,
            {"email": "nonexistent@example.com", "password": "WrongPassword!"},
            format="json",
        )
        assert wrong_pw.status_code == status.HTTP_401_UNAUTHORIZED
        assert unknown_email.status_code == status.HTTP_401_UNAUTHORIZED
        assert wrong_pw.data["detail"] == unknown_email.data["detail"]

    def test_inactive_account_rejected(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        response = self.client.post(
            self.login_url,
            {"email": "patient@example.com", "password": "ValidPassword!123"},
            format="json",
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_token_refresh_rotates_and_blacklists_old_token(self):
        login_res = self.client.post(
            self.login_url,
            {"email": "patient@example.com", "password": "ValidPassword!123"},
            format="json",
        )
        old_refresh = login_res.cookies[settings.JWT_AUTH_REFRESH_COOKIE].value

        refresh_res = self.client.post(self.refresh_url, {}, format="json")
        assert refresh_res.status_code == status.HTTP_200_OK
        new_refresh = refresh_res.cookies[settings.JWT_AUTH_REFRESH_COOKIE].value
        assert new_refresh != old_refresh

        # Reusing old refresh token must fail
        reuse_res = self.client.post(self.refresh_url, {"refresh": old_refresh}, format="json")
        assert reuse_res.status_code == status.HTTP_401_UNAUTHORIZED

    def test_logout_blacklists_refresh_token_and_clears_cookies(self):
        login_res = self.client.post(
            self.login_url,
            {"email": "patient@example.com", "password": "ValidPassword!123"},
            format="json",
        )
        refresh_token = login_res.cookies[settings.JWT_AUTH_REFRESH_COOKIE].value

        logout_res = self.client.post(self.logout_url, {}, format="json")
        assert logout_res.status_code == status.HTTP_200_OK
        assert logout_res.cookies[settings.JWT_AUTH_COOKIE].value == ""
        assert logout_res.cookies[settings.JWT_AUTH_REFRESH_COOKIE].value == ""

        # Refreshing with invalidated token must fail
        refresh_res = self.client.post(self.refresh_url, {"refresh": refresh_token}, format="json")
        assert refresh_res.status_code == status.HTTP_401_UNAUTHORIZED

    def test_expired_access_and_refresh_tokens_rejected(self):
        expired_access = AccessToken.for_user(self.user)
        expired_access.set_exp(lifetime=timedelta(seconds=-10))
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {str(expired_access)}")

        me_res = self.client.get(self.me_url)
        assert me_res.status_code == status.HTTP_401_UNAUTHORIZED

        self.client.credentials()
        expired_refresh = RefreshToken.for_user(self.user)
        expired_refresh.set_exp(lifetime=timedelta(seconds=-10))
        refresh_res = self.client.post(
            self.refresh_url, {"refresh": str(expired_refresh)}, format="json"
        )
        assert refresh_res.status_code == status.HTTP_401_UNAUTHORIZED

    def test_cookie_auth_enforces_csrf_on_unsafe_methods(self):
        csrf_client = APIClient(enforce_csrf_checks=True)
        login_res = csrf_client.post(
            self.login_url,
            {"email": "patient@example.com", "password": "ValidPassword!123"},
            format="json",
        )
        csrf_token = login_res.cookies["csrftoken"].value

        # Missing CSRF header -> 403
        no_csrf_res = csrf_client.patch(self.me_url, {"first_name": "Updated"}, format="json")
        assert no_csrf_res.status_code == status.HTTP_403_FORBIDDEN

        # With X-CSRFToken header -> 200
        with_csrf_res = csrf_client.patch(
            self.me_url,
            {"first_name": "Updated"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        assert with_csrf_res.status_code == status.HTTP_200_OK
        assert with_csrf_res.data["first_name"] == "Updated"
