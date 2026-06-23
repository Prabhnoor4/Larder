"""Load the ingestion agent's system prompts from app/prompts/.

The prompt text lives in version-controlled .md files so it's easy to read and
edit. We load them once at import time into module-level constants.
"""

from pathlib import Path

# app/agents/shared/prompts.py -> parents[2] is the app/ package directory.
PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"


def load_prompt(filename: str) -> str:
    """Read a prompt file from the app/prompts/ directory."""
    return (PROMPTS_DIR / filename).read_text(encoding="utf-8")


EXTRACTOR_SYSTEM_PROMPT = load_prompt("ingestion_extractor.md")
CRITIC_SYSTEM_PROMPT = load_prompt("ingestion_critic.md")
REFINER_SYSTEM_PROMPT = load_prompt("ingestion_refiner.md")
