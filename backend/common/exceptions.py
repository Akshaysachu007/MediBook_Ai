"""Centralized DRF exception handling for MediBook AI."""

import logging
from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from rest_framework import status
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger(__name__)


def custom_exception_handler(exc: Exception, context: dict[str, Any]) -> Response:
    """
    Standardize API error responses and prevent leaking internal stack traces.
    """
    if isinstance(exc, DjangoValidationError):
        detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        exc = DRFValidationError(detail=detail)

    response = exception_handler(exc, context)

    if response is not None:
        if isinstance(exc, DRFValidationError):
            response.data = {
                "detail": "Validation failed.",
                "errors": response.data,
            }
        elif isinstance(response.data, dict) and "detail" not in response.data:
            response.data = {"detail": str(response.data)}
        return response

    if isinstance(exc, IntegrityError):
        logger.warning("Database integrity error in %s", context.get("view"), exc_info=True)
        return Response(
            {"detail": "A database integrity conflict occurred."},
            status=status.HTTP_409_CONFLICT,
        )

    logger.exception("Unhandled exception in %s", context.get("view"))
    return Response(
        {"detail": "An internal server error occurred."},
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
