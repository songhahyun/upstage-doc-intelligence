"""Routes for F9. TODO: GET /batches/{id}/report, POST /batches/{id}/report/narrative. See docs/design.md section 5.1."""
from fastapi import APIRouter

router = APIRouter(tags=["reports"])
