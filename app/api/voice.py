"""API route for voice journaling: upload audio, transcribe, store as an entry."""

import os
import tempfile

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.entries import to_read
from app.db import get_db
from app.models import RawEntry
from app.schemas.entry import EntryRead
from app.services.transcription import SUPPORTED_AUDIO_FORMATS, transcription_service

# user_id is hardcoded for now; multi-user support comes later.
DEFAULT_USER_ID = 1

# Read the upload in 1 MB chunks so we never hold the whole file in memory.
UPLOAD_CHUNK_SIZE = 1024 * 1024

# Whisper rejects files larger than 25 MB.
MAX_AUDIO_BYTES = 25 * 1024 * 1024

router = APIRouter(prefix="/voice", tags=["voice"])


def _get_audio_extension(filename: str) -> str:
    """Return the lowercased extension (without the dot) of an audio filename."""
    _, _, extension = filename.rpartition(".")
    return extension.lower()


async def _stream_audio_to_tempfile(upload_file: UploadFile, suffix: str) -> str:
    """Stream an uploaded audio file to a temp file, enforcing the size limit.

    Args:
        upload_file: The incoming audio upload.
        suffix: File suffix (including the dot) so Whisper can detect the format.

    Returns:
        The temp file path.

    Raises:
        HTTPException: 413 if the file exceeds the 25 MB Whisper limit.
    """
    bytes_written = 0
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
        temp_path = temp_file.name
        while True:
            chunk = await upload_file.read(UPLOAD_CHUNK_SIZE)
            if not chunk:
                break
            bytes_written += len(chunk)
            # Stop early instead of buffering a file we'll reject anyway.
            if bytes_written > MAX_AUDIO_BYTES:
                os.unlink(temp_path)
                raise HTTPException(
                    status_code=413,
                    detail="Audio file exceeds the 25MB limit.",
                )
            temp_file.write(chunk)
    return temp_path


@router.post("/", response_model=EntryRead, status_code=201)
async def upload_voice_entry(
    file: UploadFile,
    db: AsyncSession = Depends(get_db),
) -> EntryRead:
    """Transcribe an uploaded audio file and store it as a journal entry."""
    filename = file.filename or ""
    extension = _get_audio_extension(filename)
    if extension not in SUPPORTED_AUDIO_FORMATS:
        supported = ", ".join(sorted(SUPPORTED_AUDIO_FORMATS))
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported audio format. Supported formats: {supported}.",
        )

    temp_path = await _stream_audio_to_tempfile(file, suffix=f".{extension}")
    try:
        try:
            transcript = await transcription_service.transcribe(temp_path)
        except RuntimeError as error:
            raise HTTPException(status_code=502, detail=str(error))

        entry = RawEntry(
            user_id=DEFAULT_USER_ID,
            content=transcript,
            source="voice",
        )
        db.add(entry)
        await db.flush()
        await db.refresh(entry)
        return to_read(entry)
    finally:
        # Always remove the temp file, even if transcription failed.
        os.unlink(temp_path)
