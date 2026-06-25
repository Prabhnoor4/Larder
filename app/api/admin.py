"""Admin API routes for manually triggering background work during testing.

Protected by a shared secret passed in the `X-Admin-Token` header and checked
against the ADMIN_TOKEN setting.
"""

import secrets
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.ingestion.graph import run_ingestion_for_user
from app.config import settings
from app.db import get_db

# user_id is hardcoded for now; multi-user support comes later.
DEFAULT_USER_ID = 1

router = APIRouter(prefix="/admin", tags=["admin"])


async def verify_admin_token(
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
) -> None:
    """Reject the request unless a valid admin token was supplied.

    Args:
        x_admin_token: The token from the X-Admin-Token request header.

    Raises:
        HTTPException: 503 if no admin token is configured, 401 if the supplied
            token is missing or wrong.
    """
    if not settings.admin_token:
        raise HTTPException(
            status_code=503,
            detail="Admin endpoints are disabled (ADMIN_TOKEN is not set).",
        )
    # Constant-time compare so we don't leak the token through timing.
    if x_admin_token is None or not secrets.compare_digest(
        x_admin_token, settings.admin_token
    ):
        raise HTTPException(status_code=401, detail="Invalid or missing admin token.")


@router.post("/run-ingestion")
async def run_ingestion(
    db: AsyncSession = Depends(get_db),
    _: None = Depends(verify_admin_token),
) -> dict[str, Any]:
    """Manually run ingestion for the default user and return the summary."""
    return await run_ingestion_for_user(db, user_id=DEFAULT_USER_ID)
