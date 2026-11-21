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

from busiimu_platform.config import PlatformSettings, Settings
from busiimu_platform.dependencies import Dependencies
from busiimu_platform.module_engine.release import builtin_registry
from busiimu_platform.observability import configure_logging
from busiimu_platform.version import PLATFORM_VERSION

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
    config = settings or PlatformSettings()
    configure_logging(config.log_level)
    dependencies = Dependencies(config)
    from busiimu_platform.services import Services

    platform_services = Services(config) if isinstance(config, PlatformSettings) else None

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await dependencies.close()
            if platform_services is not None:
                await platform_services.close()

    app = FastAPI(
        title="Busiimu Platform API",
        version=PLATFORM_VERSION,
        description="Identity, organizations, audit, modules and shared business records.",
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/v1/docs",
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.module_registry = builtin_registry()
    if platform_services is not None:
        from busiimu_platform import business_foundation, commercial_workflow
        from busiimu_platform.analytics.analyst import router as analyst_router
        from busiimu_platform.analytics.routes import router as analytics_router
        from busiimu_platform.contacts import service as contacts
        from busiimu_platform.contacts.routes import router as contacts_router
        from busiimu_platform.events.routes import router as event_router
        from busiimu_platform.identity.routes import router as identity_router
        from busiimu_platform.integrations.routes import router as integrations_router
        from busiimu_platform.knowledge.answers import router as knowledge_answers_router
        from busiimu_platform.knowledge.routes import router as knowledge_router
        from busiimu_platform.module_engine.routes import router as module_router
        from busiimu_platform.purchase import routes as purchase
        from busiimu_platform.tenancy.routes import router as tenancy_router
        from busiimu_platform.tenant_records import storage_ready as business_storage_ready
        from busiimu_platform.workflow import workflow_ready
        from busiimu_platform.workspace_notes.routes import router as notes_router

        app.state.services = platform_services
        app.include_router(identity_router)
        app.include_router(tenancy_router)
        app.include_router(module_router)
        app.include_router(notes_router)
        app.include_router(contacts_router)
        app.include_router(business_foundation.router)
        app.include_router(commercial_workflow.router)
        app.include_router(purchase.router)
        app.include_router(event_router)
        app.include_router(integrations_router)
        app.include_router(knowledge_router)
        app.include_router(knowledge_answers_router)
        app.include_router(analytics_router)
        app.include_router(analyst_router)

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
        early: Response | None = None
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            if request.headers.get("transfer-encoding"):
                early = error_response(request, 411, "length_required", "Content-Length required")
            try:
                length = int(request.headers.get("content-length", "0"))
            except ValueError:
                length = -1
            if length > 16384 or length < 0:
                early = error_response(request, 413, "payload_too_large", "Request is too large")
            if early is None:
                chunks: list[bytes] = []
                size = 0
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > 16384:
                        early = error_response(
                            request, 413, "payload_too_large", "Request is too large"
                        )
                        break
                    chunks.append(chunk)
                if (
                    early is None
                    and size
                    and request.headers.get("content-type", "").split(";")[0] != "application/json"
                ):
                    early = error_response(request, 415, "unsupported_media_type", "JSON required")
                if early is None:
                    # Starlette's cached request replays this bounded body to the route parser.
                    request._body = b"".join(chunks)
        try:
            response = early if early is not None else await call_next(request)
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
        codes = {
            400: "invalid_request",
            401: "unauthenticated",
            403: "forbidden",
            404: "resource_not_found",
            405: "method_not_allowed",
            409: "conflict",
            415: "unsupported_media_type",
            422: "validation_error",
            429: "rate_limited",
            503: "dependencies_unavailable",
        }
        messages = {404: "Resource not found", 405: "Method not allowed"}
        response = error_response(
            request,
            exception.status_code,
            codes.get(exception.status_code, "request_failed"),
            messages.get(
                exception.status_code,
                str(exception.detail) if isinstance(exception.detail, str) else "Request failed",
            ),
        )
        for key, value in (exception.headers or {}).items():
            if key.lower() in {"retry-after", "allow"}:
                response.headers[key] = value
        return response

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
        healthy = await (readiness or dependencies.readiness)()
        if healthy and platform_services is not None:
            healthy = await platform_services.identity_ready() and await contacts.storage_ready(
                platform_services
            )
            if healthy:
                healthy = await business_storage_ready(
                    platform_services, business_foundation.resources
                )
            if healthy:
                healthy = await workflow_ready(
                    platform_services,
                    (
                        *commercial_workflow.tables,
                        *purchase.tables,
                        "events.outbox",
                        "events.commercial_activity",
                        "integrations.odoo_partner_map",
                        "integrations.odoo_partner_imports",
                        "knowledge.documents",
                        "knowledge.chunks",
                    ),
                )
            if healthy:
                try:
                    await platform_services.module_registry()
                except Exception:
                    healthy = False
        if not healthy:
            return error_response(request, 503, "dependencies_unavailable", "Service is not ready")
        return Health(status="ok")

    from sqlalchemy.exc import IntegrityError, OperationalError

    from busiimu_platform.module_engine.errors import ModuleEngineError

    @app.exception_handler(ModuleEngineError)
    async def module_error(request: Request, exception: ModuleEngineError) -> JSONResponse:
        status = (
            422
            if exception.code
            in {"invalid_configuration", "unknown_module", "invalid_version", "invalid_constraint"}
            else 409
        )
        return error_response(request, status, exception.code, str(exception))

    @app.exception_handler(IntegrityError)
    async def conflict(request: Request, exception: IntegrityError) -> JSONResponse:
        return error_response(request, 409, "conflict", "Operation conflicts with current state")

    @app.exception_handler(OperationalError)
    async def unavailable(request: Request, exception: OperationalError) -> JSONResponse:
        return error_response(request, 503, "dependencies_unavailable", "Service is not ready")

    return app
