"""API routes for uploading and inspecting project archives."""

import os
import tempfile
import zipfile
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import ProjectUpload, RawEntry
from app.schemas.project import ProjectUploadRead, ProjectUploadStatus
from app.services.project_extractor import project_extractor

# user_id is hardcoded for now; multi-user support comes later.
DEFAULT_USER_ID = 1

# Read the uploaded file in 1 MB chunks so we never hold the whole zip in memory.
UPLOAD_CHUNK_SIZE = 1024 * 1024

router = APIRouter(prefix="/projects", tags=["projects"])


def _build_manifest_summary(manifest: dict[str, Any]) -> dict[str, Any]:
    """Build the lightweight manifest view returned by the API.

    Drops the large `processed_content` and file bodies, keeping just the
    counts, tree, and the list of selected file paths.
    """
    manifest = manifest or {}
    # selected_files is a list of [path, content]; we only want the paths here.
    selected_file_paths = [entry[0] for entry in manifest.get("selected_files", [])]
    return {
        "file_categories": manifest.get("file_categories", {}),
        "total_files": manifest.get("total_files", 0),
        "total_size_bytes": manifest.get("total_size_bytes", 0),
        "excluded_patterns": manifest.get("excluded_patterns", []),
        "selected_file_paths": selected_file_paths,
        "file_tree": manifest.get("file_tree", {}),
        "is_deleted": manifest.get("_deleted", False),
    }


def to_upload_read(upload: ProjectUpload) -> ProjectUploadRead:
    """Convert a ProjectUpload row into its API response shape."""
    return ProjectUploadRead(
        id=upload.id,
        filename=upload.filename,
        file_size=upload.file_size,
        status=ProjectUploadStatus(upload.status),
        raw_entry_id=upload.raw_entry_id,
        manifest_summary=_build_manifest_summary(upload.manifest),
        created_at=upload.created_at,
        updated_at=upload.updated_at,
    )


async def _stream_upload_to_tempfile(upload_file: UploadFile) -> tuple[str, int]:
    """Stream an uploaded file to a temp file on disk.

    Returns the temp file path and the total number of bytes written.
    """
    bytes_written = 0
    # delete=False so the file survives after we close it; we clean it up later.
    with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as temp_file:
        temp_path = temp_file.name
        while True:
            chunk = await upload_file.read(UPLOAD_CHUNK_SIZE)
            if not chunk:
                break
            temp_file.write(chunk)
            bytes_written += len(chunk)
    return temp_path, bytes_written


@router.post("/upload", response_model=ProjectUploadRead, status_code=201)
async def upload_project(
    file: UploadFile,
    db: AsyncSession = Depends(get_db),
) -> ProjectUploadRead:
    """Upload a project zip, extract a manifest, and store it.

    Creates both a ProjectUpload (with the manifest) and a linked RawEntry whose
    content is the LLM-ready text, so the project flows into the same ingestion
    pipeline as journal entries.
    """
    temp_path, file_size = await _stream_upload_to_tempfile(file)
    try:
        try:
            manifest = await project_extractor.extract(temp_path)
        except zipfile.BadZipFile:
            raise HTTPException(status_code=400, detail="Uploaded file is not a valid zip archive.")
        except ValueError as error:
            # Raised when the project is too big — the message says what to exclude.
            raise HTTPException(status_code=400, detail=str(error))

        # Store the curated text as a RawEntry so the agent can pick it up later.
        raw_entry = RawEntry(
            user_id=DEFAULT_USER_ID,
            content=manifest.processed_content,
            source="project_upload",
        )
        db.add(raw_entry)
        await db.flush()  # assign raw_entry.id before linking it below

        upload = ProjectUpload(
            user_id=DEFAULT_USER_ID,
            raw_entry_id=raw_entry.id,
            filename=file.filename or "project.zip",
            file_size=file_size,
            manifest=manifest.model_dump(),
            processed_content=manifest.processed_content,
            status="triaged",
        )
        db.add(upload)
        await db.flush()
        await db.refresh(upload)
        return to_upload_read(upload)
    finally:
        # Always remove the temp file, even if extraction failed.
        os.unlink(temp_path)


@router.get("/{upload_id}", response_model=ProjectUploadRead)
async def get_upload(
    upload_id: int,
    db: AsyncSession = Depends(get_db),
) -> ProjectUploadRead:
    """Return a single upload's status and manifest summary."""
    upload = await db.get(ProjectUpload, upload_id)
    if upload is None:
        raise HTTPException(status_code=404, detail="Upload not found")
    return to_upload_read(upload)


@router.delete("/{upload_id}", status_code=204)
async def delete_upload(
    upload_id: int,
    db: AsyncSession = Depends(get_db),
) -> None:
    """Soft-delete an upload by marking it in the manifest.

    The ProjectUpload model has no dedicated metadata column yet, so we record
    the soft-delete marker inside the manifest JSON. Reassigning a new dict (not
    mutating in place) is what makes SQLAlchemy notice the change.
    """
    upload = await db.get(ProjectUpload, upload_id)
    if upload is None:
        raise HTTPException(status_code=404, detail="Upload not found")

    upload.manifest = {
        **(upload.manifest or {}),
        "_deleted": True,
        "_deleted_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.flush()
