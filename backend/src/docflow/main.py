"""FastAPI application factory."""
from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from docflow.api.routes import batches, documents, health, reports, review
from docflow.config import Settings, get_settings
from docflow.storage.blob_store import BlobStore
from docflow.storage.db import create_db_engine, create_session_factory, init_db


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    engine = create_db_engine(settings.database_url)  # does not connect yet

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        init_db(engine)
        yield
        engine.dispose()

    app = FastAPI(
        title="Upstage Document Intelligence Pipeline", version="0.1.0", lifespan=lifespan
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    app.state.blobs = BlobStore(settings.blob_dir, settings.blob_ttl_hours)

    app.include_router(health.router, prefix="/api")
    app.include_router(batches.router, prefix="/api")
    app.include_router(documents.router, prefix="/api")
    app.include_router(review.router, prefix="/api")
    app.include_router(reports.router, prefix="/api")
    return app


app = create_app()
