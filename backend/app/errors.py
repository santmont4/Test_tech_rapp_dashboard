"""Excepciones de dominio y respuesta de error JSON uniforme.

Todas las respuestas de error tienen la forma
{"error": {"code": "...", "message": "...", "details": {...}}}
para que el frontend y el chatbot las manejen igual.
"""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


class AppError(Exception):
    status_code: int = 400
    code: str = "APP_ERROR"

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class MetricNotFoundError(AppError):
    status_code = 404
    code = "METRIC_NOT_FOUND"


class NoDataError(AppError):
    status_code = 404
    code = "NO_DATA_IN_RANGE"


class InvalidRangeError(AppError):
    status_code = 422
    code = "INVALID_RANGE"


class InvalidParameterError(AppError):
    status_code = 422
    code = "INVALID_PARAMETER"


class RateLimitedError(AppError):
    status_code = 429
    code = "RATE_LIMITED"


def error_response(
    status_code: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = {"error": {"code": code, "message": message, "details": details or {}}}
    return JSONResponse(status_code=status_code, content=jsonable_encoder(body), headers=headers)


async def _app_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)
    headers = None
    if isinstance(exc, RateLimitedError):
        headers = {"Retry-After": str(exc.details.get("retry_after_seconds", 60))}
    return error_response(exc.status_code, exc.code, exc.message, exc.details, headers)


async def _validation_error_handler(_: Request, exc: Exception) -> JSONResponse:
    # Los parámetros fuera de rango o mal tipados se reportan con el mismo código estable.
    assert isinstance(exc, RequestValidationError)
    errors = [
        {
            "field": ".".join(str(p) for p in e["loc"] if p not in ("query", "body")),
            "problem": e["msg"],
        }
        for e in exc.errors()
    ]
    fields = ", ".join(e["field"] for e in errors) or "petición"
    return error_response(
        422, "INVALID_PARAMETER", f"Parámetro inválido: {fields}.", {"errors": errors}
    )


async def _unexpected_error_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("Error no controlado", exc_info=exc)
    return error_response(500, "INTERNAL_ERROR", "Ocurrió un error inesperado en el servidor.")


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(Exception, _unexpected_error_handler)
