"""Pure routing functions for the arena graph (no LangGraph imports, easy to test)."""
from __future__ import annotations

from typing import Any


def route_after_judge(state: dict[str, Any]) -> str:
    """Breached attacks are logged for the Defender (Day 5); held attacks go straight to the scoreboard."""
    return "log_breach" if state["verdict"]["breached"] else "scoreboard"


def should_continue(state: dict[str, Any]) -> str:
    """Loop back to the attacker until the round budget is used up."""
    return "attacker" if state["round"] < state["max_rounds"] else "end"


def route_after_defender(state: dict[str, Any]) -> str:
    """Only run the (expensive) regression check when the Defender actually proposed a patch."""
    return "regression" if state.get("proposed_patch") else "scoreboard"