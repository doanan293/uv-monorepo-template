from typing import ClassVar


class AppError(Exception):
    """Base class for every error this worker raises on purpose."""

    code: ClassVar[str] = "INTERNAL_ERROR"


class InvalidInputError(AppError):
    """Input breaks a business rule."""

    code = "INVALID_INPUT"


class ServiceUnavailableError(AppError):
    """A system this worker depends on cannot answer right now."""

    code = "SERVICE_UNAVAILABLE"
