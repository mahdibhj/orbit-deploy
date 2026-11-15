"""One error shape for the whole API: `{"detail": str, "code": str, "fields"?: {name: [messages]}}`.

The frontend shows `detail` as is, so it is always a human sentence, and a form maps `fields` onto its inputs."""

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler


class OrbitError(exceptions.APIException):
    """A business rule refused the request: 400 with a stable code the frontend can react to."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "refused"

    def __init__(self, detail, code=None, status_code=None):
        super().__init__(detail, code)
        if status_code:
            self.status_code = status_code
        self.orbit_code = code or self.default_code


def _first_message(data):
    if isinstance(data, list) and data:
        return _first_message(data[0])
    if isinstance(data, dict) and data:
        return _first_message(next(iter(data.values())))
    return str(data)


def custom_exception_handler(exc, context):
    if isinstance(exc, DjangoValidationError):
        exc = exceptions.ValidationError(exc.messages)
    response = exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, exceptions.ValidationError):
        data = exc.detail
        if isinstance(data, dict):
            fields = {k: [str(m) for m in (v if isinstance(v, list) else [v])] for k, v in data.items()}
            detail = fields.pop("non_field_errors", None)
            body = {"detail": (detail or [_first_message(data)])[0], "code": "invalid", "fields": fields}
        else:
            body = {"detail": _first_message(data), "code": "invalid"}
        return Response(body, status=response.status_code)

    code = getattr(exc, "orbit_code", None) or getattr(exc, "default_code", "error")
    if hasattr(exc, "get_codes"):
        codes = exc.get_codes()
        if isinstance(codes, str):
            code = getattr(exc, "orbit_code", None) or codes
    detail = exc.detail if isinstance(exc.detail, str) else _first_message(exc.detail)
    return Response({"detail": str(detail), "code": code}, status=response.status_code, headers=response.headers)
