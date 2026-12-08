from fastapi import FastAPI

from catalog_service.api.errors import ProblemApp, register_error_handlers
from catalog_service.api.routers import health, items


def create_app() -> FastAPI:
    """Build the FastAPI application with its routers and error handlers.

    Returns:
        The configured application.
    """
    app = ProblemApp(title="catalog-service")
    app.include_router(health.router)
    app.include_router(items.router)
    register_error_handlers(app)
    return app
