"""Export API: turn achievements into downloadable resumes, reviews, and packets."""

from datetime import datetime
from typing import Literal

import markdown as markdown_lib
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.tools.drafting import (
    draft_promo_packet,
    draft_resume_bullets,
    draft_review_narrative,
)

# user_id is hardcoded for now; multi-user support comes later.
DEFAULT_USER_ID = 1

ExportFormat = Literal["markdown", "pdf"]

router = APIRouter(prefix="/export", tags=["export"])


class ResumeExportRequest(BaseModel):
    """Request to export resume bullets."""

    achievement_ids: list[int]
    format: ExportFormat = "markdown"
    tone: str = "professional"


class ReviewExportRequest(BaseModel):
    """Request to export a performance-review narrative."""

    start_date: datetime
    end_date: datetime
    format: ExportFormat = "markdown"


class PromoPacketExportRequest(BaseModel):
    """Request to export a promotion case document."""

    start_date: datetime
    end_date: datetime
    format: ExportFormat = "markdown"


def _markdown_to_pdf(markdown_text: str) -> bytes:
    """Render Markdown text to PDF bytes.

    WeasyPrint is imported lazily so the app still starts if its native
    libraries aren't installed in a given environment.
    """
    try:
        from weasyprint import HTML
    except Exception as error:  # noqa: BLE001 - surface a clear, actionable message
        raise HTTPException(
            status_code=501,
            detail=f"PDF export is unavailable on this server: {error}",
        )

    html_body = markdown_lib.markdown(markdown_text)
    html_document = (
        "<html><head><meta charset='utf-8'></head>"
        f"<body>{html_body}</body></html>"
    )
    pdf_bytes: bytes = HTML(string=html_document).write_pdf()
    return pdf_bytes


def _build_download_response(
    markdown_text: str, filename_base: str, export_format: ExportFormat
) -> Response:
    """Return the document as a downloadable Markdown or PDF response."""
    if export_format == "pdf":
        pdf_bytes = _markdown_to_pdf(markdown_text)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename_base}.pdf"'
            },
        )

    return Response(
        content=markdown_text,
        media_type="text/markdown",
        headers={
            "Content-Disposition": f'attachment; filename="{filename_base}.md"'
        },
    )


@router.post("/resume")
async def export_resume(
    request: ResumeExportRequest, db: AsyncSession = Depends(get_db)
) -> Response:
    """Export resume bullets for the chosen achievements as Markdown or PDF."""
    bullets = await draft_resume_bullets(
        db,
        achievement_ids=request.achievement_ids,
        user_id=DEFAULT_USER_ID,
        tone=request.tone,
    )
    bullet_lines = "\n".join(f"- {bullet}" for bullet in bullets)
    markdown_text = f"# Resume Highlights\n\n{bullet_lines}\n"
    return _build_download_response(markdown_text, "resume", request.format)


@router.post("/review")
async def export_review(
    request: ReviewExportRequest, db: AsyncSession = Depends(get_db)
) -> Response:
    """Export a performance-review narrative for a date range."""
    narrative = await draft_review_narrative(
        db,
        start_date=request.start_date,
        end_date=request.end_date,
        user_id=DEFAULT_USER_ID,
    )
    markdown_text = f"# Performance Review\n\n{narrative}\n"
    return _build_download_response(markdown_text, "performance-review", request.format)


@router.post("/promo-packet")
async def export_promo_packet(
    request: PromoPacketExportRequest, db: AsyncSession = Depends(get_db)
) -> Response:
    """Export a promotion case document organized by competency area."""
    markdown_text = await draft_promo_packet(
        db,
        start_date=request.start_date,
        end_date=request.end_date,
        user_id=DEFAULT_USER_ID,
    )
    return _build_download_response(markdown_text, "promotion-case", request.format)
