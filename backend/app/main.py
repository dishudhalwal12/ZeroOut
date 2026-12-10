"""
FastAPI application assembly and SPA hosting.

Registers middleware (gzip, CORS, trusted hosts in production),
security/cache headers, the 13 API routers, /health, and the
path-traversal-guarded SPA static serving for frontend/dist.
Production secret validation and Vercel schema reconciliation are
delegated to core.config and database.reconcile.
"""

import logging
import os
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import cast

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import (
    assistant,
    auth,
    batches,
    dashboard,
    facilities,
    inventory,
    medicines,
    predictions,
    procurement,
    redistribution,
    reports,
    simulation,
    transfers,
)
from app.core.body_guard import RequestSizeLimitMiddleware
from app.core.config import get_settings, validate_production_secret
from app.core.security import limiter
from app.database.base import Base
from app.database.reconcile import reconcile_vercel_schema
from app.database.session import SessionLocal, engine, get_db
from app.models import Prediction, User
from app.services.prediction_worker import prediction_worker
from app.utils.seed import initialize_database

settings = get_settings()
logger = logging.getLogger("zeroout")


def _reconcile_vercel_schema() -> None:
    """Reconcile the ``app.main`` engine (wrapper keeping the legacy name)."""
    reconcile_vercel_schema(engine)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    # Production schema comes exclusively from Alembic (never create_all)
    # on Render/Docker; local dev/test may create tables when Alembic was
    # not run manually. Demo seeding runs only outside production (or
    # ALLOW_DEMO_SEED=true); in production the initial admin is
    # bootstrapped from ADMIN_* env vars.
    #
    # Vercel serverless (VERCEL=1) differs in two ways: there is no
    # release-phase migration step, so schema creation is idempotent
    # create_all on cold start (a no-op when Alembic already ran), and
    # daemon threads freeze after each invocation, so predictions are
    # warmed inline -- never via the background thread -- the one time
    # the demo seed first populates an empty database.
    """
    Startup/shutdown lifecycle.

    Validates the production secret, creates/reconciles schema only in
    dev or on Vercel, seeds/bootstraps per policy, warms predictions
    (inline once on Vercel seed, background thread elsewhere), and shuts
    the worker down outside serverless freezes.
    """
    validate_production_secret(settings)
    is_vercel = os.getenv("VERCEL") == "1"
    needs_warmup = False
    seeded_now = False
    try:
        if settings.ENVIRONMENT != "production" or is_vercel:
            Base.metadata.create_all(bind=engine)
            if is_vercel:
                _reconcile_vercel_schema()
        db = SessionLocal()
        try:
            had_users = db.query(User).count() == 0
            result = initialize_database(
                db,
                environment=settings.ENVIRONMENT,
                allow_demo_seed=settings.allow_demo_seed,
                admin_email=settings.ADMIN_EMAIL,
                admin_password=settings.ADMIN_PASSWORD,
            )
            seeded_now = had_users and "facilities" in result and result.get("status") != 0
            needs_warmup = db.query(Prediction).count() == 0
        finally:
            db.close()
    except RuntimeError:
        # Fail startup cleanly (e.g. production bootstrap without ADMIN_*).
        raise
    except Exception:
        if settings.ENVIRONMENT == "production":
            # Fail fast in production: never swallow DB/init failures.
            raise
        logger.exception("Error during application startup initialization")

    if needs_warmup:
        if is_vercel:
            if seeded_now:
                # One-time synchronous warm on the initial demo seed so
                # judges see populated predictions immediately; failures
                # are logged, never fatal -- POST /api/predictions/run
                # also runs inline on Vercel and can be retried.
                try:
                    prediction_worker.run_inline()
                except Exception:
                    logger.exception("Inline prediction warmup failed on initial seed")
        else:
            prediction_worker.trigger()

    yield

    if not is_vercel:
        prediction_worker.shutdown(timeout=2.0)


def _is_production(environment: str) -> bool:
    """True when the environment string is exactly 'production' (docs disabled, HSTS on)."""
    return environment == "production"


_is_prod = _is_production(settings.ENVIRONMENT)
app = FastAPI(
    title=settings.APP_NAME,
    description="Predictive Healthcare Medicine Supply Intelligence Network",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None if _is_prod else "/docs",
    redoc_url=None if _is_prod else "/redoc",
    openapi_url=None if _is_prod else "/openapi.json",
)

app.state.limiter = limiter


async def _rate_limit_exceeded(request: Request, exc: Exception) -> Response:
    """Adapt slowapi's synchronous 429 handler to Starlette's async handler.

    (slowapi's handler is sync; add_exception_handler expects a coroutine
    handler, so we wrap it instead of ignoring the type.)
    """
    return _rate_limit_exceeded_handler(request, cast(RateLimitExceeded, exc))


app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded)


@app.exception_handler(IntegrityError)
async def integrity_error_handler(_request: Request, exc: IntegrityError) -> JSONResponse:
    """Map FK/constraint violations to a clean 422 instead of an opaque 500."""
    logger.warning("Integrity constraint violation: %s", exc.orig if hasattr(exc, "orig") else exc)
    return JSONResponse(
        status_code=422,
        content={"detail": "Referenced record does not exist or violates a data constraint"},
    )

app.add_middleware(GZipMiddleware, minimum_size=500)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
if settings.ENVIRONMENT == "production":
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts_list)
app.add_middleware(RequestSizeLimitMiddleware)

# Register API routers
for router_module in [
    auth,
    dashboard,
    facilities,
    medicines,
    inventory,
    batches,
    predictions,
    redistribution,
    transfers,
    procurement,
    simulation,
    assistant,
    reports,
]:
    app.include_router(router_module.router)

# Pre-build every route dependant and effective-route context on this startup
# (main) thread. FastAPI otherwise builds included-router parameter fields
# lazily on the first request in a worker thread; that construction runs
# through ModelField, whose internal warnings suppression is not
# thread-safe, intermittently leaking Pydantic
# UnsupportedFieldAttributeWarning ('alias' on a standalone parameter field).
# Generating the schema once here performs all of that construction
# single-threaded at startup, so request handling never rebuilds fields.
app.openapi()


@app.get("/health", response_model=None)
def health_check(db: Session = Depends(get_db)) -> dict[str, str] | JSONResponse:
    """GET /health: constant-shape liveness/readiness probe (503 with a generic payload on DB failure)."""
    try:
        db.execute(text("SELECT 1"))
        return {"status": "healthy", "database": "connected", "app": settings.APP_NAME}
    except Exception:
        # Never echo driver/DSN details to the client.
        logger.exception("Health check database probe failed")
        return JSONResponse(
            status_code=503,
            content={"status": "unhealthy", "database": "error"},
        )


_CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; style-src-attr 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)

_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")


@app.middleware("http")
async def add_security_headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """
    Middleware: nosniff, X-Frame-Options DENY, Referrer/Permissions policies, CSP (except docs), HSTS in production.
    """
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()"
    )
    if not request.url.path.startswith(_DOCS_PATHS):
        response.headers.setdefault("Content-Security-Policy", _CONTENT_SECURITY_POLICY)
    if settings.ENVIRONMENT == "production":
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response


# Serve React production build when present
_REPO_ROOT = Path(__file__).resolve().parents[2]
_CANDIDATE_DISTS = [
    _REPO_ROOT / "frontend" / "dist",
    Path.cwd() / "frontend" / "dist",
    Path.cwd().parent / "frontend" / "dist",
]
FRONTEND_DIST = next((p for p in _CANDIDATE_DISTS if (p / "index.html").exists()), _CANDIDATE_DISTS[0])
_HAS_FRONTEND = (FRONTEND_DIST / "index.html").exists()

if _HAS_FRONTEND and (FRONTEND_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")


@app.middleware("http")
async def add_cache_headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Middleware: hashed /assets immutable forever; HTML shell no-store so deploys never serve a stale index."""
    response = await call_next(request)
    if request.url.path.startswith("/assets/"):
        # Hashed JS/CSS chunks are content-addressed: cache forever.
        response.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
    elif response.headers.get("content-type", "").startswith("text/html"):
        # The SPA shell must never be cached, or a stale index.html can point
        # at chunk files that no longer exist after a redeploy.
        response.headers.setdefault("Cache-Control", "no-cache, no-store, must-revalidate")
        response.headers.setdefault("Pragma", "no-cache")
        response.headers.setdefault("Expires", "0")
    return response


@app.get("/favicon.ico", include_in_schema=False)
async def favicon() -> Response:
    """Serve favicon.ico/favicon.svg from the built frontend when present, else 204."""
    for name in ("favicon.ico", "favicon.svg"):
        icon_path = FRONTEND_DIST / name
        if icon_path.exists() and icon_path.is_file():
            return FileResponse(str(icon_path))
    return Response(status_code=204)


@app.get("/", include_in_schema=False)
async def serve_root() -> Response:
    """GET /: serve the SPA shell when built, else a JSON pointer to docs/health."""
    if _HAS_FRONTEND:
        return FileResponse(str(FRONTEND_DIST / "index.html"))
    return JSONResponse(
        status_code=200,
        content={
            "app": settings.APP_NAME,
            "status": "running",
            "message": "Backend API is active. Build frontend/dist to serve the React UI from /.",
            "docs": "/docs",
            "health": "/health",
        },
    )


def resolve_static_candidate(full_path: str) -> Path | None:
    """Return a resolved file inside the built frontend, or None.

    Guards the SPA catch-all against path traversal: any path that
    escapes ``frontend/dist`` is rejected before it can be served.
    """
    dist_root = FRONTEND_DIST.resolve()
    candidate = (dist_root / full_path).resolve()
    if full_path and candidate.is_relative_to(dist_root) and candidate.is_file():
        return candidate
    return None


@app.get("/{full_path:path}", include_in_schema=False)
async def serve_spa(request: Request, full_path: str) -> Response:
    """
    SPA catch-all (traversal-guarded): serve an exact frontend file when safe, else the SPA shell; API paths 404.
    """
    if full_path.startswith("api/") or full_path in ("health", "docs", "openapi.json", "redoc"):
        return JSONResponse(status_code=404, content={"detail": "Not found"})
    if not _HAS_FRONTEND:
        return JSONResponse(status_code=404, content={"detail": "Not found"})

    candidate = resolve_static_candidate(full_path)
    if candidate is not None:
        return FileResponse(str(candidate))
    return FileResponse(str(FRONTEND_DIST.resolve() / "index.html"))
