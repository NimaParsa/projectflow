"""Consistent error envelope: {"error": {"code", "message", "details"}}."""
from django.core.exceptions import PermissionDenied, ValidationError as DjangoValidationError
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler


class DomainError(Exception):
    code = "DOMAIN_ERROR"
    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(self, message, details=None, code=None, status_code=None):
        super().__init__(message)
        self.message = message
        self.details = details or {}
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code


def _envelope(code, message, details, http_status):
    return Response({"error": {"code": code, "message": message, "details": details}}, status=http_status)


def api_exception_handler(exc, context):
    if isinstance(exc, DomainError):
        return _envelope(exc.code, exc.message, exc.details, exc.status_code)
    if isinstance(exc, DjangoValidationError):
        details = exc.message_dict if hasattr(exc, "error_dict") else {"non_field_errors": exc.messages}
        return _envelope("VALIDATION_ERROR", "Validation failed.", details, 400)
    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, PermissionDenied):
        exc = exceptions.PermissionDenied()

    response = exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, exceptions.ValidationError):
        code, message = "VALIDATION_ERROR", "Validation failed."
        details = response.data if isinstance(response.data, dict) else {"non_field_errors": response.data}
    else:
        code = getattr(exc, "default_code", "error").upper()
        message = str(getattr(exc, "detail", "Error"))
        details = {}
    return _envelope(code, message, details, response.status_code)
