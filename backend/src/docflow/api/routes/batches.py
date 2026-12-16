"""Routes for F1. TODO: POST /batches, POST /batches/{id}/documents (multi-file upload + duplicate info), GET /batches/{id}. See docs/design.md section 5.1."""
from fastapi import APIRouter

router = APIRouter(tags=["batches"])
