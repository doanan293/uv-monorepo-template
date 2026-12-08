from fastapi import FastAPI

from order_service.api.errors import ProblemApp, register_error_handlers
from order_service.api.routers import health, orders


def create_app() -> FastAPI:
    """Build the FastAPI application with its routers and error handlers.

    Returns:
        The configured application.
    """
    app = ProblemApp(title="order-service")
    app.include_router(health.router)
    app.include_router(orders.router)
    register_error_handlers(app)
    return app
