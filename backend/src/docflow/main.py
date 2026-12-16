"""FastAPI application factory."""
from fastapi import FastAPI

from docflow.api.routes import batches, documents, health, reports, review


def create_app() -> FastAPI:
    app = FastAPI(title="Upstage Document Intelligence Pipeline", version="0.1.0")
    app.include_router(health.router, prefix="/api")
    app.include_router(batches.router, prefix="/api")
    app.include_router(documents.router, prefix="/api")
    app.include_router(review.router, prefix="/api")
    app.include_router(reports.router, prefix="/api")
    return app


app = create_app()
