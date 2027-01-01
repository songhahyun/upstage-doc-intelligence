"""FastAPI application factory."""
from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from docflow.api.routes import batches, documents, health, reports, review
from docflow.clients.base import RateLimiter, UpstageHttp
from docflow.clients.upstage_classify import UpstageClassifyClient
from docflow.clients.upstage_extract import UpstageExtractClient
from docflow.clients.upstage_ocr import UpstageOcrClient
from docflow.config import Settings, get_settings
from docflow.pipeline.orchestrator import Pipeline
from docflow.storage.blob_store import BlobStore
from docflow.storage.db import create_db_engine, create_session_factory, init_db


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    engine = create_db_engine(settings.database_url)  # does not connect yet
    upstage = UpstageHttp(
        settings.upstage_api_key,
        settings.upstage_base_url,
        timeout_seconds=settings.upstage_timeout_seconds,
        max_attempts=settings.upstage_max_attempts,
        backoff_seconds=settings.upstage_retry_backoff_seconds,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        init_db(engine)
        yield
        upstage.close()
        engine.dispose()

    app = FastAPI(
        title="Upstage Document Intelligence Pipeline", version="0.1.0", lifespan=lifespan
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    app.state.blobs = BlobStore(settings.blob_dir, settings.blob_ttl_hours)
    app.state.pipeline = Pipeline(
        app.state.session_factory,
        app.state.blobs,
        UpstageClassifyClient(upstage, limiter=RateLimiter(settings.upstage_classify_rps)),
        UpstageOcrClient(upstage, limiter=RateLimiter(settings.upstage_ocr_rps)),
        UpstageExtractClient(
            upstage,
            limiter=RateLimiter(settings.upstage_extract_rps),
            timeout_seconds=settings.upstage_extract_timeout_seconds,
        ),
        tau_cls=settings.tau_cls,
        tau_ocr=settings.tau_ocr,
        max_concurrency=settings.max_concurrency,
    )

    app.include_router(health.router, prefix="/api")
    app.include_router(batches.router, prefix="/api")
    app.include_router(documents.router, prefix="/api")
    app.include_router(review.router, prefix="/api")
    app.include_router(reports.router, prefix="/api")
    return app


app = create_app()
