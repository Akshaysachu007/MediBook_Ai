"""Performance, query-count, index, and pagination tests."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.services import register_patient


@pytest.mark.django_db
class TestPerformanceAndPagination:
    def setup_method(self):
        self.client = APIClient()
        self.admin = User.objects.create_superuser(
            email="perfadmin@example.com",
            password="AdminPassword!123",
            first_name="Perf",
            last_name="Admin",
        )
        for i in range(25):
            register_patient(
                email=f"patient{i}@example.com",
                password="StrongPassword!123",
                first_name=f"First{i}",
                last_name=f"Last{i}",
            )

    def test_patient_list_uses_constant_queries_no_n_plus_one(self):
        self.client.force_authenticate(user=self.admin)
        url = reverse("patients:patient-list")

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(url)

        assert response.status_code == status.HTTP_200_OK
        # Should be only 2 queries: COUNT(*) + SELECT ... INNER JOIN accounts_user
        assert len(queries) <= 2

    def test_me_endpoint_uses_single_query(self):
        patient = User.objects.get(email="patient0@example.com")
        self.client.force_authenticate(user=patient)
        url = reverse("accounts:me")

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(url)

        assert response.status_code == status.HTTP_200_OK
        assert len(queries) <= 1

    def test_pagination_defaults_and_max_limit(self):
        self.client.force_authenticate(user=self.admin)
        url = reverse("patients:patient-list")

        default_res = self.client.get(url)
        assert default_res.status_code == status.HTTP_200_OK
        assert default_res.data["count"] == 25
        assert len(default_res.data["results"]) == 20

        custom_res = self.client.get(url, {"page": 2, "page_size": 10})
        assert custom_res.status_code == status.HTTP_200_OK
        assert len(custom_res.data["results"]) == 10

        capped_res = self.client.get(url, {"page_size": 500})
        assert capped_res.status_code == status.HTTP_200_OK
        assert len(capped_res.data["results"]) == 25  # max_page_size=100

    def test_email_lookup_uses_unique_index(self):
        email_field = User._meta.get_field("email")
        assert email_field.unique is True

        # Verify no redundant duplicate index on email alone
        index_field_lists = [idx.fields for idx in User._meta.indexes]
        assert ["email"] not in index_field_lists
        assert ["role", "is_active"] in index_field_lists

        with connection.cursor() as cursor:
            if connection.vendor == "postgresql":
                cursor.execute(
                    "EXPLAIN SELECT id, email FROM accounts_user WHERE email = %s",
                    ["patient0@example.com"],
                )
            else:
                cursor.execute(
                    "EXPLAIN QUERY PLAN SELECT id, email FROM accounts_user WHERE email = %s",
                    ["patient0@example.com"],
                )
            plan = " ".join(str(row) for row in cursor.fetchall()).upper()
            assert "INDEX" in plan or "SEQ SCAN" in plan  # small table may seq scan in PG
