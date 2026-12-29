"""Main FastAPI application."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.config import settings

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


app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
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


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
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
