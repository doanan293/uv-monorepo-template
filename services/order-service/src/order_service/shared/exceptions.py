from typing import ClassVar


class AppError(Exception):
    """Base class for every error this service raises on purpose."""

    code: ClassVar[str] = "INTERNAL_ERROR"


class NotFoundError(AppError):
    """A requested resource does not exist."""

    code = "NOT_FOUND"


class InvalidInputError(AppError):
    """Input breaks a business rule."""

    code = "INVALID_INPUT"


class ServiceUnavailableError(AppError):
    """A system this service depends on cannot answer right now."""

    code = "SERVICE_UNAVAILABLE"
