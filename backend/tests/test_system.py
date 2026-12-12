"""Tests for health check and OpenAPI schema endpoints."""

import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient


@pytest.mark.django_db
class TestSystemEndpoints:
    def setup_method(self):
        self.client = APIClient()

    def test_health_check_ok(self):
        response = self.client.get(reverse("health-check"))
        assert response.status_code == status.HTTP_200_OK
        assert response.data == {"status": "ok", "database": "ok"}

    def test_openapi_schema_accessible(self):
        response = self.client.get(reverse("schema"))
        assert response.status_code == status.HTTP_200_OK
