from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel


class ProjectUploadStatus(str, Enum):
    """Lifecycle states for an uploaded project."""

    UPLOADED = "uploaded"
    TRIAGED = "triaged"
    PROCESSED = "processed"
    FAILED = "failed"


class ProjectUploadRead(BaseModel):
    """An uploaded project as returned by the API.

    `manifest_summary` is a trimmed view of the stored manifest — it leaves out
    the heavy `processed_content` and raw file bodies so the response stays small.
    """

    id: int
    filename: str
    file_size: int
    status: ProjectUploadStatus
    raw_entry_id: Optional[int]
    manifest_summary: dict[str, Any]
    created_at: datetime
    updated_at: datetime
