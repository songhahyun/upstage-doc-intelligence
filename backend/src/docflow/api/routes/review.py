"""Routes for F5. TODO: GET /review/tasks, GET /review/tasks/{id}, POST .../classification, POST .../extraction. See docs/design.md section 5.1."""
from fastapi import APIRouter

router = APIRouter(tags=["review"])
