import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse, Response

from busiimu_platform.config import Settings
from busiimu_platform.dependencies import Dependencies
from busiimu_platform.observability import configure_logging

logger = logging.getLogger("busiimu.request")
REQUEST_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
Readiness = Callable[[], Awaitable[bool]]


class Health(BaseModel):
    status: str


class ErrorInfo(BaseModel):
    code: str
    message: str
    details: list[str]


class ErrorResponse(BaseModel):
    error: ErrorInfo
    request_id: str


def error_response(request: Request, status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "error": {"code": code, "message": message, "details": []},
            "request_id": request.state.request_id,
        },
    )


def create_app(settings: Settings | None = None, readiness: Readiness | None = None) -> FastAPI:
    config = settings or Settings()
    configure_logging(config.log_level)
    dependencies = Dependencies(config)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await dependencies.close()

    app = FastAPI(
        title="Busiimu Platform API",
        version="0.1.0-dev",
        description="Phase 1 foundation. Business capabilities are not implemented.",
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/v1/docs",
        redoc_url=None,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_origins,
        allow_methods=["GET"],
        allow_headers=["X-Request-ID"],
        expose_headers=["X-Request-ID"],
        allow_credentials=False,
    )

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        supplied = request.headers.get("x-request-id", "")
        request.state.request_id = supplied if REQUEST_ID.fullmatch(supplied) else uuid4().hex
        started = perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            response = error_response(request, 500, "internal_error", "Internal server error")
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        logger.info(
            "request_completed",
            extra={
                "request_id": request.state.request_id,
                "method": request.method,
                "status_code": response.status_code,
                "duration_ms": round((perf_counter() - started) * 1000, 2),
            },
        )
        return response

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exception: HTTPException) -> JSONResponse:
        codes = {404: "resource_not_found", 405: "method_not_allowed"}
        messages = {404: "Resource not found", 405: "Method not allowed"}
        return error_response(
            request,
            exception.status_code,
            codes.get(exception.status_code, "request_failed"),
            messages.get(exception.status_code, "Request failed"),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exception: RequestValidationError) -> JSONResponse:
        return error_response(request, 422, "validation_error", "Request validation failed")

    @app.get("/health/live", response_model=Health, tags=["health"])
    async def live() -> Health:
        return Health(status="ok")

    @app.get(
        "/health/ready",
        response_model=Health,
        tags=["health"],
        responses={503: {"model": ErrorResponse}},
    )
    async def ready(request: Request) -> Health | JSONResponse:
        if not await (readiness or dependencies.readiness)():
            return error_response(request, 503, "dependencies_unavailable", "Service is not ready")
        return Health(status="ok")

    return app
