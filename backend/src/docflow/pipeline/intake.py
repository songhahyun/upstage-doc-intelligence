"""Batch upload intake (F1): validate files, hash them, store originals, flag file duplicates.

No external API is called here. New originals stay `UPLOADED`; the orchestrator (M2) moves
them to `CLASSIFYING`. File duplicates go straight to the terminal `DUPLICATE_FILE` state.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from docflow.pipeline.states import DocumentStatus as S
from docflow.pipeline.states import can_transition
from docflow.pipeline.steps.dedupe import find_file_duplicate
from docflow.storage.blob_store import BlobStore
from docflow.storage.models import Batch, Document, new_id, utcnow
from docflow.utils.hashing import sha256_hex

ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg"}

# The hash lookup and the insert must not interleave between two uploads of the same file.
# A process-wide lock covers one server process; several workers would need a DB-level guard.
_intake_lock = threading.Lock()


@dataclass(frozen=True)
class IncomingFile:
    filename: str
    data: bytes
    truncated: bool = False  # True if the reader stopped at the size limit


@dataclass(frozen=True)
class FileError:
    filename: str
    code: str
    message: str


class UploadRejected(Exception):
    """The whole upload is refused; nothing was stored."""

    def __init__(self, message: str, errors: list[FileError]) -> None:
        super().__init__(message)
        self.message = message
        self.errors = errors


def clean_filename(raw: str | None) -> str:
    """Base name only, whichever path separator the client used."""
    name = PureWindowsPath(PurePosixPath(raw or "").name).name.strip()
    return name[:255] or "unnamed"


def sniff_image_type(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    return None


def validate_file(file: IncomingFile, max_bytes: int) -> FileError | None:
    name = file.filename
    if PurePosixPath(name.lower()).suffix not in ALLOWED_EXTENSIONS:
        return FileError(name, "unsupported_type", "Only .png, .jpg and .jpeg files are accepted.")
    if file.truncated or len(file.data) > max_bytes:
        return FileError(
            name, "too_large", f"File is larger than {max_bytes // (1024 * 1024)} MB."
        )
    if not file.data:
        return FileError(name, "empty", "File is empty.")
    if sniff_image_type(file.data) is None:
        return FileError(name, "not_an_image", "File content is not a PNG or JPEG image.")
    return None


def ingest_files(
    session: Session,
    blobs: BlobStore,
    batch: Batch,
    files: list[IncomingFile],
    *,
    max_bytes: int,
    max_files_per_batch: int,
) -> list[Document]:
    """Validate every file first; store all or nothing. Returns documents in upload order."""
    if not files:
        raise UploadRejected("No files were uploaded.", [])

    errors = [err for f in files if (err := validate_file(f, max_bytes)) is not None]
    if errors:
        raise UploadRejected("Some files were rejected; nothing was uploaded.", errors)

    with _intake_lock:
        existing = session.scalar(
            select(func.count()).select_from(Document).where(Document.batch_id == batch.id)
        )
        if existing + len(files) > max_files_per_batch:
            raise UploadRejected(
                f"A batch holds at most {max_files_per_batch} files "
                f"({existing} already uploaded, {len(files)} in this request).",
                [],
            )

        documents: list[Document] = []
        written_keys: list[str] = []
        try:
            for file in files:
                documents.append(_ingest_one(session, blobs, batch, file, written_keys))
                # Flush so a later file in the same request sees this one as an original.
                session.flush()
            session.commit()
        except Exception:
            session.rollback()
            for key in written_keys:
                blobs.delete(key)
            raise
    return documents


def ingest_new_batch(
    session: Session,
    blobs: BlobStore,
    name: str | None,
    files: list[IncomingFile],
    *,
    max_bytes: int,
    max_files_per_batch: int,
) -> tuple[Batch, list[Document]]:
    """Create a batch together with its first files, in one transaction.

    If the upload is rejected (or fails), the batch is not created either, so no batch is
    left without documents. A batch of file duplicates only is still created: its
    duplicate documents belong to it.
    """
    batch = Batch(id=new_id("b"), name=name)
    session.add(batch)  # flushed with the first query inside ingest_files, under the lock
    try:
        documents = ingest_files(
            session,
            blobs,
            batch,
            files,
            max_bytes=max_bytes,
            max_files_per_batch=max_files_per_batch,
        )
    except Exception:
        session.rollback()  # also discards the pending batch
        raise
    return batch, documents


def _ingest_one(
    session: Session,
    blobs: BlobStore,
    batch: Batch,
    file: IncomingFile,
    written_keys: list[str],
) -> Document:
    digest = sha256_hex(file.data)
    original = find_file_duplicate(session, digest)
    now = utcnow()
    doc = Document(
        batch_id=batch.id,
        filename=file.filename,
        file_sha256=digest,
        status=S.UPLOADED,
        created_at=now,
        updated_at=now,
    )
    session.add(doc)
    session.flush()  # assigns doc.id

    if original is not None:
        assert can_transition(S.UPLOADED, S.DUPLICATE_FILE)
        doc.status = S.DUPLICATE_FILE
        doc.duplicate_kind = "file"
        doc.duplicate_of = original
        return doc

    key = f"images/{doc.id}.{sniff_image_type(file.data)}"
    blobs.put(key, file.data)
    written_keys.append(key)
    doc.blob_path = key
    doc.blob_expires_at = blobs.expires_at(now)
    return doc
