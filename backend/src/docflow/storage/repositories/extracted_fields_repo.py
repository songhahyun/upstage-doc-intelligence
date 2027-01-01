"""Repository: extracted fields and transaction cells (F3/F4)."""
from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from docflow.domain.confidence import GateDecision
from docflow.domain.enums import FieldScope
from docflow.domain.extraction import ExtractionResult
from docflow.privacy.masking import display_value, is_pii
from docflow.storage.models import ExtractedField


def replace_for_document(
    session: Session, document_id: str, result: ExtractionResult, decision: GateDecision
) -> None:
    """Store every value of an extraction, replacing an earlier run of the same document."""
    session.execute(delete(ExtractedField).where(ExtractedField.document_id == document_id))
    for item in result.values():
        location = result.locations.get(item.path)
        grounding = decision.groundings.get(item.path)
        flags = decision.flags.get(item.path, [])
        session.add(
            ExtractedField(
                document_id=document_id,
                scope=FieldScope.DOCUMENT if item.row_index is None else FieldScope.TRANSACTION_CELL,
                field_name=item.name,
                row_index=item.row_index,
                value_display=display_value(item.name, item.value),
                is_pii=is_pii(item.name),
                ie_confidence=result.confidences.get(item.path),
                ocr_confidence=grounding.min_confidence if grounding else None,
                bbox_json=(
                    {"page": location.page, "boxes": [list(b) for b in location.boxes]}
                    if location and location.boxes
                    else None
                ),
                grounded=grounding.status == "grounded" if grounding else None,
                validation_flags_json=[{"code": f.code.value, "detail": f.detail} for f in flags],
                needs_review=bool(flags),
            )
        )


def list_for_document(session: Session, document_id: str) -> list[ExtractedField]:
    """Statement fields first, then cells row by row (insertion order)."""
    stmt = select(ExtractedField).where(ExtractedField.document_id == document_id)
    return list(session.scalars(stmt.order_by(ExtractedField.id)))
