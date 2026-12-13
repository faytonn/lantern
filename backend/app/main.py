"""FastAPI application factory."""

import time
import uuid
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.db import DBSessionMiddleware, get_engine
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging, get_logger

log = get_logger("lantern.api")


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    worker = None
    if settings.embedded_worker:
        from app.services.jobs import EmbeddedWorker

        worker = EmbeddedWorker(settings.worker_poll_seconds)
        worker.start()
    log.info("api_started", environment=settings.environment, embedded_worker=bool(worker))
    yield
    if worker:
        worker.stop_event.set()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    app = FastAPI(
        title="Lantern API",
        version="1.0.0",
        description="Semantic exploration, annotation and semi-automated evaluation of answers to open questions.",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
    )

    @app.middleware("http")
    async def request_logging(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        structlog.contextvars.bind_contextvars(request_id=request_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            structlog.contextvars.clear_contextvars()
        elapsed = (time.perf_counter() - start) * 1000
        response.headers["x-request-id"] = request_id
        if not request.url.path.endswith("/health"):
            log.info("request", method=request.method, path=request.url.path, status=response.status_code, ms=round(elapsed, 1), request_id=request_id)
        return response

    app.add_middleware(DBSessionMiddleware)
    install_error_handlers(app)
    app.include_router(api_router)

    @app.get("/api/health", tags=["health"])
    def health() -> dict:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        pool = engine.pool
        return {"status": "ok", "db_pool": {"checked_out": pool.checkedout(), "size": pool.size(), "overflow": pool.overflow()}}

    return app


app = create_app()
