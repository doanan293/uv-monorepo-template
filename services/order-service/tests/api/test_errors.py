import importlib
from http import HTTPStatus
from pathlib import Path
from typing import NoReturn

from fastapi import HTTPException
from fastapi.testclient import TestClient

from order_service.api.app import create_app
from order_service.shared.exceptions import (
    AppError,
    InvalidInputError,
    NotFoundError,
    ServiceUnavailableError,
)


def _problem(error: Exception) -> tuple[int, str, dict[str, object]]:
    """Raise `error` from a route and return status, content type and body."""
    app = create_app()

    def boom() -> NoReturn:
        raise error

    app.add_api_route("/boom", boom, response_model=None)
    response = TestClient(app).get("/boom")
    return response.status_code, response.headers["content-type"], response.json()


def test_not_found_is_problem_json() -> None:
    status, content_type, body = _problem(NotFoundError("Item x not found"))

    assert status == 404
    assert content_type == "application/problem+json"
    assert body == {
        "type": "about:blank",
        "title": "Not Found",
        "status": 404,
        "detail": "Item x not found",
        "code": "NOT_FOUND",
    }


def test_invalid_input_is_problem_json() -> None:
    status, content_type, body = _problem(
        InvalidInputError("Quantity must be positive")
    )

    assert status == 422
    assert content_type == "application/problem+json"
    assert body == {
        "type": "about:blank",
        "title": HTTPStatus(422).phrase,
        "status": 422,
        "detail": "Quantity must be positive",
        "code": "INVALID_INPUT",
    }


def test_dependency_down_is_problem_json() -> None:
    status, content_type, body = _problem(
        ServiceUnavailableError("Catalog service is unavailable")
    )

    assert status == 503
    assert content_type == "application/problem+json"
    assert body == {
        "type": "about:blank",
        "title": "Service Unavailable",
        "status": 503,
        "detail": "Catalog service is unavailable",
        "code": "SERVICE_UNAVAILABLE",
    }


def test_unmapped_business_error_is_internal_problem_json() -> None:
    class SurpriseError(AppError):
        """A business error nobody mapped to a status."""

    status, content_type, body = _problem(SurpriseError("boom"))

    assert status == HTTPStatus.INTERNAL_SERVER_ERROR
    assert content_type == "application/problem+json"
    assert body["code"] == "INTERNAL_ERROR"
    assert body["detail"] == HTTPStatus.INTERNAL_SERVER_ERROR.phrase


def test_request_validation_error_is_problem_json() -> None:
    response = TestClient(create_app()).get("/api/v1/orders/not-a-uuid")

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "VALIDATION_ERROR"
    assert response.json()["status"] == HTTPStatus.UNPROCESSABLE_ENTITY


def test_unknown_route_is_problem_json() -> None:
    response = TestClient(create_app()).get("/nope")

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "NOT_FOUND"


def test_openapi_documents_errors_as_problem_json() -> None:
    schema = create_app().openapi()

    responses = [
        operation["responses"][status]
        for path in schema["paths"].values()
        for operation in path.values()
        for status in operation["responses"]
        if status in {"404", "422", "503"}
        and "content" in operation["responses"][status]
    ]
    assert responses
    assert all("application/problem+json" in r["content"] for r in responses)


def test_method_not_allowed_keeps_the_allow_header() -> None:
    response = TestClient(create_app()).post("/api/v1/orders/not-a-uuid")

    assert response.status_code == HTTPStatus.METHOD_NOT_ALLOWED
    assert response.headers["content-type"] == "application/problem+json"
    assert "GET" in response.headers["allow"]


def test_http_exception_with_a_structured_detail_stays_problem_json() -> None:
    app = create_app()

    def conflict() -> NoReturn:
        raise HTTPException(409, detail={"field": "name"}, headers={"X-Why": "dup"})

    app.add_api_route("/conflict", conflict, response_model=None)
    response = TestClient(app).get("/conflict")

    assert response.status_code == HTTPStatus.CONFLICT
    assert response.headers["x-why"] == "dup"
    assert response.json()["code"] == "CONFLICT"
    assert "field" in response.json()["detail"]


def test_unknown_http_status_keeps_its_number() -> None:
    app = create_app()

    def teapot() -> NoReturn:
        raise HTTPException(499, detail="client closed")

    app.add_api_route("/closed", teapot, response_model=None)
    response = TestClient(app).get("/closed")

    assert response.status_code == 499
    assert response.json()["status"] == 499


def test_unexpected_exception_is_problem_json_without_its_message() -> None:
    app = create_app()

    def crash() -> NoReturn:
        raise RuntimeError("db at 10.0.0.5 refused")

    app.add_api_route("/crash", crash, response_model=None)
    response = TestClient(app, raise_server_exceptions=False).get("/crash")

    assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "INTERNAL_ERROR"
    assert "10.0.0.5" not in response.text


def test_every_domain_error_defines_its_own_code() -> None:
    for path in Path(__file__).parents[2].glob("src/*/domain/**/exceptions.py"):
        module = ".".join(path.relative_to(path.parents[4]).with_suffix("").parts[-4:])
        importlib.import_module(module)
    leaves = [c for c in _subclasses(AppError) if c.__module__.endswith(".exceptions")]
    shared = {c for c in leaves if ".shared." in c.__module__}
    domain = [c for c in leaves if c not in shared]
    assert domain
    assert all("code" in vars(c) for c in domain), [
        c.__name__ for c in domain if "code" not in vars(c)
    ]


def _subclasses(base: type[AppError]) -> list[type[AppError]]:
    found: list[type[AppError]] = []
    for child in base.__subclasses__():
        found.append(child)
        found.extend(_subclasses(child))
    return found
