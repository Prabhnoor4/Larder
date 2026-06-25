"""MCP server exposing the career-memory tools to external clients.

Each MCP tool is a thin wrapper around an existing app tool in app/tools/. The
wrappers open their own database session and convert results into plain,
JSON-serializable values so clients like Claude Desktop can consume them.
"""

from datetime import datetime
from typing import Any

from mcp.server.fastmcp import FastMCP

from app.db import AsyncSessionLocal
from app.models import Achievement
from app.tools import aggregation, drafting
from app.tools.achievements import get_achievement, search_achievements_hybrid

# user_id is hardcoded for now; multi-user support comes later.
DEFAULT_USER_ID = 1

mcp = FastMCP("career-memory")


def _achievement_to_dict(achievement: Achievement) -> dict[str, Any]:
    """Serialize an achievement into a plain, JSON-friendly dict."""
    return {
        "id": achievement.id,
        "title": achievement.title,
        "narrative": achievement.narrative,
        "category": achievement.category,
        "skills": achievement.skills,
        "impact_summary": achievement.impact_summary,
        "status": achievement.status,
        "started_at": achievement.started_at.isoformat() if achievement.started_at else None,
        "completed_at": achievement.completed_at.isoformat() if achievement.completed_at else None,
    }


@mcp.tool()
async def search_achievements(query: str, limit: int = 10) -> list[dict[str, Any]]:
    """Search achievements by meaning and keywords (hybrid search).

    Args:
        query: What to search for.
        limit: Maximum number of results.
    """
    async with AsyncSessionLocal() as db:
        results = await search_achievements_hybrid(
            db, query=query, user_id=DEFAULT_USER_ID, limit=limit
        )
    return [_achievement_to_dict(item) for item in results]


@mcp.tool()
async def get_achievement_detail(achievement_id: int) -> dict[str, Any] | None:
    """Get the full details of a single achievement by id."""
    async with AsyncSessionLocal() as db:
        achievement = await get_achievement(db, achievement_id, user_id=DEFAULT_USER_ID)
    return _achievement_to_dict(achievement) if achievement else None


@mcp.tool()
async def aggregate_skills() -> list[dict[str, Any]]:
    """Summarize the user's skills by how often and how recently they appear."""
    async with AsyncSessionLocal() as db:
        skills = await aggregation.aggregate_skills(db, user_id=DEFAULT_USER_ID)
    # Convert datetimes to strings so the result is JSON-serializable.
    return [
        {
            "skill": item["skill"],
            "frequency": item["frequency"],
            "last_used": item["last_used"].isoformat() if item["last_used"] else None,
        }
        for item in skills
    ]


@mcp.tool()
async def identify_gaps(target_role: str | None = None) -> dict[str, Any]:
    """Compare the user's skills to a target role and suggest focus areas."""
    async with AsyncSessionLocal() as db:
        return await aggregation.identify_gaps(
            db, user_id=DEFAULT_USER_ID, target_role=target_role
        )


@mcp.tool()
async def draft_resume_bullets(
    achievement_ids: list[int], tone: str = "professional", count: int = 5
) -> list[str]:
    """Turn specific achievements into resume bullet points."""
    async with AsyncSessionLocal() as db:
        return await drafting.draft_resume_bullets(
            db,
            achievement_ids=achievement_ids,
            user_id=DEFAULT_USER_ID,
            tone=tone,
            count=count,
        )


@mcp.tool()
async def draft_review_narrative(
    start_date: str, end_date: str, category_breakdown: bool = True
) -> str:
    """Draft a performance-review narrative for a date range.

    Args:
        start_date: Start of the review period, as an ISO date (YYYY-MM-DD).
        end_date: End of the review period, as an ISO date (YYYY-MM-DD).
        category_breakdown: Whether to organize the narrative by category.
    """
    async with AsyncSessionLocal() as db:
        return await drafting.draft_review_narrative(
            db,
            start_date=datetime.fromisoformat(start_date),
            end_date=datetime.fromisoformat(end_date),
            user_id=DEFAULT_USER_ID,
            category_breakdown=category_breakdown,
        )


@mcp.tool()
async def find_star_examples(theme: str, count: int = 3) -> list[dict[str, Any]]:
    """Find achievements matching a theme and format them as STAR stories."""
    async with AsyncSessionLocal() as db:
        return await drafting.find_star_examples(
            db, theme=theme, user_id=DEFAULT_USER_ID, count=count
        )
