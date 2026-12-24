"""FastAPI dependencies. Resources are created once in `create_app` and kept on app.state."""
from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from docflow.config import Settings
from docflow.pipeline.orchestrator import Pipeline
from docflow.storage.blob_store import BlobStore


def get_db(request: Request) -> Iterator[Session]:
    session: Session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_blobs(request: Request) -> BlobStore:
    return request.app.state.blobs


def get_pipeline(request: Request) -> Pipeline:
    return request.app.state.pipeline


DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]
Blobs = Annotated[BlobStore, Depends(get_blobs)]
AppPipeline = Annotated[Pipeline, Depends(get_pipeline)]
