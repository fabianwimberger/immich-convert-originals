"""Main FastAPI application."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.config import settings
from app.security import (
    host_is_allowed,
    is_state_changing_method,
    normalize_origin,
    origin_allowed_by_cors,
    origin_matches_request,
    referer_matches_request,
    request_origin_schemes,
)

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL, logging.INFO),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting Immich Library Converter...")
    settings.ensure_directories()

    from app.database import init_db
    from app.services.lifecycle import (
        reconcile_interrupted_runs,
        scrub_legacy_run_keys,
        seed_settings,
    )
    from app.services.run_queue import run_queue

    await init_db()
    await seed_settings()
    await scrub_legacy_run_keys()
    await reconcile_interrupted_runs()
    await run_queue.start()

    yield

    logger.info("Shutting down...")
    await run_queue.stop()


app = FastAPI(
    title="Immich Library Converter",
    description="Web UI for batch-transcoding an Immich library to JPEG XL and AV1",
    version=__version__,
    lifespan=lifespan,
)


def _normalized_cors_origins(origins: list[str]) -> list[str]:
    normalized = []
    for origin in origins:
        value = str(origin).strip()
        if not value:
            continue
        if value == "*":
            normalized.append("*")
            continue
        canonical = normalize_origin(value)
        normalized.append(canonical if canonical is not None else value)
    return normalized


app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_normalized_cors_origins(settings.CORS_ORIGINS),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# The frontend is plain scripts/CSS served from this origin. Inline styles are
# still used for a few conditional layout attributes, so style-src keeps
# 'unsafe-inline'; scripts are limited to same-origin files with no inline
# handlers. connect-src allows ws:/wss: to any host because the UI can talk
# to a WebSocket through the same reverse proxy.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self' ws: wss:; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'; "
    "form-action 'self'"
)


def _is_docs_path(path: str) -> bool:
    # Swagger UI and ReDoc load their scripts/styles from a CDN and inline
    # their bootstrap config, so the app CSP would break them.
    return (
        path == "/openapi.json"
        or path == "/docs"
        or path.startswith("/docs/")
        or path == "/redoc"
        or path.startswith("/redoc/")
    )


def _is_cross_site_request(request: Request) -> bool:
    # Browser metadata: reliable behind proxies that rewrite Host or omit
    # X-Forwarded-Proto.
    fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
    if fetch_site == "same-origin":
        return False

    host = request.headers.get("host", "")
    schemes = request_origin_schemes(
        request.url.scheme, request.headers.get("x-forwarded-proto")
    )
    origin = request.headers.get("origin")
    if origin is not None:
        if origin_allowed_by_cors(origin, settings.CORS_ORIGINS):
            return False
        if fetch_site == "cross-site":
            return True
        return not origin_matches_request(origin, schemes, host)
    if fetch_site == "cross-site":
        return True
    referer = request.headers.get("referer")
    if referer is not None:
        return not referer_matches_request(referer, schemes, host)
    # No Origin/Referer: curl and other scripts, which have no ambient cookies
    # or auth to abuse in a CSRF attack.
    return False


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    if not host_is_allowed(request.headers.get("host"), settings.TRUSTED_HOSTS):
        return JSONResponse(status_code=403, content={"detail": "Host not allowed"})
    if is_state_changing_method(request.method) and _is_cross_site_request(request):
        return JSONResponse(
            status_code=403, content={"detail": "Cross-origin request blocked"}
        )

    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    if not _is_docs_path(request.url.path):
        response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


from app.routes import albums, assets, runs, websocket  # noqa: E402
from app.routes import settings as settings_routes  # noqa: E402

app.include_router(settings_routes.router, prefix="/api/settings", tags=["settings"])
app.include_router(assets.router, prefix="/api/assets", tags=["assets"])
app.include_router(albums.router, prefix="/api/albums", tags=["albums"])
app.include_router(runs.router, prefix="/api/runs", tags=["runs"])
app.include_router(websocket.router, tags=["websocket"])


@app.get("/api/health")
async def health_check():
    return {"status": "healthy"}


# Mount static frontend last so it doesn't shadow /api routes.
app.mount("/", StaticFiles(directory=settings.FRONTEND_DIR, html=True), name="frontend")
