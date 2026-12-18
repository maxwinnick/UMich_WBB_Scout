"""AI Assistant / MCP tools: grade vs rank, and Stars from outside ESPN's top 100."""

from __future__ import annotations

from typing import Literal

from app.api.util import clean
from app.tools import tool


@tool(read_only=True)
def star_sources(power_only: bool = False, min_class: int = 2020) -> dict:
    """Where Stars (90th+ percentile college impact) come from by ESPN status: top 100, ESPN 101+, never listed (US), international.

    Args:
        power_only: Only count Stars whose best season was in a power conference (SEC, Big Ten, ACC, Big 12, Big East, Pac-12).
        min_class: First HS class to include (classes before 2020 can't be inferred for unlisted players).
    """
    from app.recruiting_insights import star_sources as f

    return clean(f(min_class=min_class, power_only=power_only))


@tool(read_only=True)
def players_outside_espn_top100(class_year: int | None = None,
                                status: Literal["ESPN 101+", "Unlisted (US)", "International"] | None = None,
                                min_tier: Literal["Star", "Starter", "Rotation"] = "Starter",
                                power_only: bool = False, limit: int = 40) -> list:
    """Players who were outside ESPN's top 100 (ranked 101+, never listed, or international) and still reached a given college tier.

    Args:
        class_year: HS class (e.g. 2022). Omit for all classes 2020+.
        status: Restrict to one ESPN status.
        min_tier: Minimum college outcome tier.
        power_only: Only players whose best season was in a power conference.
        limit: Max rows.
    """
    from app.recruiting_insights import outside_top100 as f

    return clean(f(class_year, status, min_tier, power_only, limit=limit))


@tool(read_only=True)
def grade_vs_rank() -> dict:
    """How well ESPN grade vs ESPN rank predict college outcomes, outcome by grade and by rank band, and points lost per rank step."""
    from app.recruiting_insights import grade_vs_rank as f

    return clean(f())
