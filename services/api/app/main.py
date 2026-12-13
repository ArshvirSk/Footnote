"""FastAPI application entry point."""

from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from uuid import uuid4

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from services.api.app.config import settings
from services.api.app.db import engine
from services.api.app.logging import get_logger, setup_logging
from services.api.app.observability import extract_client_id_from_request_path, init_sentry
from services.api.app.routes import (
    admin,
    analytics,
    audits,
    auth,
    billing,
    brand,
    clients,
    collection,
    content,
    edge,
    entities,
    fix,
    gaps,
    health,
    integrations,
    memos,
    outreach,
    portal,
    prompts,
    publishing,
    refresh,
    reports,
    research,
    search_analytics,
    storage,
    third_party,
    tracking,
    websites,
)

logger = get_logger(__name__)


def setup_observability() -> None:
    """Configure Sentry (PII-scrubbed) when SENTRY_DSN is set."""
    if init_sentry(with_fastapi=True):
        logger.info("observability_initialized")

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan: setup and teardown."""
    setup_logging(settings.log_level, environment=settings.environment)
    settings.assert_production_safe()
    setup_observability()
    logger.info("api_starting", environment=settings.environment)
    try:
        yield
    finally:
        logger.info("api_shutting_down")
        await engine.dispose()


app = FastAPI(
    title="Footnote API",
    description="Managed SEO + AEO/GEO platform API",
    version="0.1.0",
    lifespan=lifespan,
)

_allowed_origins = [
    o.strip() for o in settings.cors_origins.split(",") if o.strip()
] or ["http://localhost:3000", "http://127.0.0.1:3000"]


@app.middleware("http")
async def add_security_headers(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Bind request_id/client_id log context, enforce body limits, and attach security headers."""
    request_id = (request.headers.get("x-request-id") or "").strip() or str(uuid4())
    client_id_ctx = extract_client_id_from_request_path(
        request.url.path,
        request.query_params.get("client_id"),
    )
    structlog.contextvars.clear_contextvars()
    ctx_fields: dict[str, str] = {
        "request_id": request_id,
        "http_method": request.method,
        "http_path": request.url.path,
    }
    if client_id_ctx:
        ctx_fields["client_id"] = client_id_ctx
    structlog.contextvars.bind_contextvars(**ctx_fields)

    try:
        max_bytes = max(1024, int(settings.max_request_body_bytes))
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > max_bytes:
                    resp = JSONResponse(status_code=413, content={"detail": "Request payload too large"})
                    resp.headers["X-Request-Id"] = request_id
                    return resp
            except ValueError:
                resp = JSONResponse(status_code=400, content={"detail": "Invalid Content-Length header"})
                resp.headers["X-Request-Id"] = request_id
                return resp

        elif request.method in ("POST", "PUT", "PATCH"):
            body = await request.body()
            if len(body) > max_bytes:
                resp = JSONResponse(status_code=413, content={"detail": "Request payload too large"})
                resp.headers["X-Request-Id"] = request_id
                return resp

        try:
            response = await call_next(request)
        except Exception:
            logger.exception("unhandled_request_error", path=request.url.path)
            response = JSONResponse(
                status_code=500,
                content={"detail": "Internal server error"},
            )
        response.headers.setdefault("X-Request-Id", request_id)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if request.url.path.startswith("/feeds/"):
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self' 'unsafe-inline'; img-src 'self' https: data:; frame-ancestors 'none'; base-uri 'self'",
            )
        else:
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            )
        if (
            settings.environment.strip().lower() == "production"
            or request.headers.get("x-forwarded-proto", "").lower() == "https"
            or request.url.scheme == "https"
        ):
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.url.path.startswith("/api/v1/auth"):
            response.headers["Cache-Control"] = "no-store"
        return response
    finally:
        structlog.contextvars.clear_contextvars()


# CORS — registered AFTER custom http middleware so it wraps all responses
# (including caught 500 JSON responses) on the outermost layer.
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "X-Internal-Service", "Stripe-Signature"],
)

# Mount routes
app.include_router(health.router)
app.include_router(auth.router, prefix="/api/v1")
app.include_router(admin.router, prefix="/api/v1")
app.include_router(portal.router, prefix="/api/v1")
app.include_router(clients.router, prefix="/api/v1")
app.include_router(prompts.router, prefix="/api/v1")
app.include_router(collection.router, prefix="/api/v1")
app.include_router(research.router, prefix="/api/v1")
app.include_router(tracking.router, prefix="/api/v1")
app.include_router(integrations.router, prefix="/api/v1")
app.include_router(content.router, prefix="/api/v1")
app.include_router(publishing.router, prefix="/api/v1")
app.include_router(edge.router, prefix="/api/v1")
app.include_router(edge.feeds_public_router)
app.include_router(billing.router, prefix="/api/v1")
app.include_router(gaps.router, prefix="/api/v1")
app.include_router(fix.router, prefix="/api/v1")
app.include_router(audits.router, prefix="/api/v1")
app.include_router(websites.router, prefix="/api/v1")
app.include_router(brand.router, prefix="/api/v1")
app.include_router(entities.router, prefix="/api/v1")
app.include_router(analytics.router, prefix="/api/v1")
app.include_router(refresh.router, prefix="/api/v1")
app.include_router(third_party.router, prefix="/api/v1")
app.include_router(outreach.router, prefix="/api/v1")
app.include_router(memos.router, prefix="/api/v1")
app.include_router(storage.router, prefix="/api/v1")
app.include_router(reports.router, prefix="/api/v1")
app.include_router(search_analytics.router, prefix="/api/v1")
