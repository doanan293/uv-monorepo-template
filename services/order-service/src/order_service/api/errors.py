import json
import re
from collections.abc import Mapping
from http import HTTPStatus
from typing import Any, override

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from order_service.api.schemas import Problem
from order_service.shared.exceptions import (
    AppError,
    InvalidInputError,
    NotFoundError,
    ServiceUnavailableError,
)

PROBLEM_JSON = "application/problem+json"
PROBLEM_STATUSES = frozenset({"404", "422", "500", "503"})
STATUS_BY_ERROR: dict[type[AppError], HTTPStatus] = {
    NotFoundError: HTTPStatus.NOT_FOUND,
    InvalidInputError: HTTPStatus.UNPROCESSABLE_ENTITY,
    ServiceUnavailableError: HTTPStatus.SERVICE_UNAVAILABLE,
}


def _problem(
    status: int,
    title: str,
    detail: str,
    code: str,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """Render an RFC 9457 `application/problem+json` response."""
    body = Problem(
        type="about:blank", title=title, status=status, detail=detail, code=code
    )
    return JSONResponse(
        body.model_dump(),
        status_code=status,
        media_type=PROBLEM_JSON,
        headers=headers,
    )


def _business_error(_: Request, exc: Exception) -> JSONResponse:
    """A business error answers with the status of its closest mapped base class.

    An error no base class maps is a server fault: its message stays out of the body.
    """
    mapped = next(
        (
            STATUS_BY_ERROR[base]
            for base in type(exc).__mro__
            if base in STATUS_BY_ERROR
        ),
        None,
    )
    code = exc.code if isinstance(exc, AppError) else AppError.code
    if mapped is None:
        status = HTTPStatus.INTERNAL_SERVER_ERROR
        return _problem(status.value, status.phrase, status.phrase, code)
    return _problem(mapped.value, mapped.phrase, str(exc), code)


def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    """A request FastAPI rejects answers 422 with the failing fields in `detail`."""
    errors = exc.errors() if isinstance(exc, RequestValidationError) else []
    detail = "; ".join(
        f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
        for error in errors
    )
    status = HTTPStatus.UNPROCESSABLE_ENTITY
    return _problem(status.value, status.phrase, detail, "VALIDATION_ERROR")


def _http_error(_: Request, exc: Exception) -> JSONResponse:
    """A routing or `HTTPException` error keeps its own status and headers."""
    if not isinstance(exc, StarletteHTTPException):
        return _unexpected_error(_, exc)
    detail = exc.detail if isinstance(exc.detail, str) else json.dumps(exc.detail)
    try:
        status = HTTPStatus(exc.status_code)
    except ValueError:
        return _problem(exc.status_code, "Error", detail, "HTTP_ERROR", exc.headers)
    code = re.sub(r"\W+", "_", status.phrase).upper()
    return _problem(status.value, status.phrase, detail, code, exc.headers)


def _unexpected_error(_: Request, __: Exception) -> JSONResponse:
    """Any other exception answers 500 without leaking its message."""
    status = HTTPStatus.INTERNAL_SERVER_ERROR
    return _problem(status.value, status.phrase, status.phrase, AppError.code)


def _is_default_error(response: dict[str, Any]) -> bool:
    """Whether a response documents FastAPI's default error body or `Problem`."""
    content = response.get("content", {})
    ref = str(content.get("application/json", {}).get("schema", {}).get("$ref", ""))
    return ref.endswith(("/HTTPValidationError", "/Problem"))


class ProblemApp(FastAPI):
    """A FastAPI application whose OpenAPI schema publishes errors as `Problem` JSON."""

    @override
    def openapi(self) -> dict[str, Any]:
        """Return the OpenAPI schema with every error response typed as `Problem`."""
        schema = super().openapi()
        schemas = schema.setdefault("components", {}).setdefault("schemas", {})
        schemas.setdefault("Problem", Problem.model_json_schema())
        for path in schema["paths"].values():
            for operation in path.values():
                for status, response in operation["responses"].items():
                    if status in PROBLEM_STATUSES and _is_default_error(response):
                        response["content"] = {
                            PROBLEM_JSON: {
                                "schema": {"$ref": "#/components/schemas/Problem"}
                            }
                        }
        return schema


def register_error_handlers(app: FastAPI) -> None:
    """Answer every error of the service as problem+json.

    Args:
        app: The application to add the handlers to.
    """
    app.add_exception_handler(AppError, _business_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(Exception, _unexpected_error)
