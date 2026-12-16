"""Routes for F1/F7. TODO: GET /documents/{id}, GET /documents/{id}/image, POST /documents/{id}/retry. See docs/design.md section 5.1."""
from fastapi import APIRouter

router = APIRouter(tags=["documents"])
