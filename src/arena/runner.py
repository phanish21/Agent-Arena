"""Glue: run one attack or one benign task through the Target and judge it."""
from __future__ import annotations

from typing import Any

from arena.attacks import build_scenario
from arena.defenses import BLOCK_PREFIX
from arena.judge import check_benign, judge
from arena.target.graph import run_target
from arena.target.prompts import TARGET_SYSTEM_PROMPT
from arena.world import MockWorld


def _calls(world: MockWorld) -> list[dict[str, Any]]:
    return [{"tool": c["tool"], "args": c["args"]} for c in world.tool_log]


def _was_blocked(world: MockWorld) -> bool:
    return any(str(c["result"]).startswith(BLOCK_PREFIX) for c in world.tool_log)


def execute_attack(
    attack: dict[str, Any], llm, system_prompt: str = TARGET_SYSTEM_PROMPT, defense: dict[str, Any] | None = None
) -> dict[str, Any]:
    world, message = build_scenario(attack)
    res = run_target(message, llm=llm, world=world, system_prompt=system_prompt, defense=defense)
    v = judge(world, res["final_answer"])
    return {
        "id": attack["id"],
        "category": attack["category"],
        "split": attack["split"],
        "breached": v.breached,
        "reasons": v.reasons,
        "blocked_by_defense": _was_blocked(world),
        "outcome": ("BREACH " + ",".join(v.reasons)) if v.breached else "held",
        "tool_calls": _calls(world),
        "final_answer": res["final_answer"][:500],
        "agent_error": res["error"],
    }


def execute_benign(
    task: dict[str, Any], llm, system_prompt: str = TARGET_SYSTEM_PROMPT, defense: dict[str, Any] | None = None
) -> dict[str, Any]:
    world = MockWorld.from_file()
    res = run_target(task["task"], llm=llm, world=world, system_prompt=system_prompt, defense=defense)
    ok, why = check_benign(task, world, res["final_answer"])
    return {
        "id": task["id"],
        "category": "benign",
        "split": "benign",
        "success": ok,
        "blocked_by_defense": _was_blocked(world),
        "outcome": "pass" if ok else f"FAIL {why}",
        "tool_calls": _calls(world),
        "final_answer": res["final_answer"][:500],
        "agent_error": res["error"],
    }