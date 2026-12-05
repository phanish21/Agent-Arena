"""Regression check for a candidate patch: replay the attack + a few normal tasks.

A patch is rejected only if the DEFENSE broke a normal task (a legitimate action was blocked
or redacted), which is deterministic and not fooled by random LLM mistakes.
"""
from __future__ import annotations

from typing import Any

from arena.attacks import build_scenario, load_benign
from arena.defenses import BLOCK_PREFIX, patch_caused_regression
from arena.judge import check_benign, judge
from arena.retry import with_retries
from arena.target.graph import run_target
from arena.world import MockWorld

REGRESSION_TASK_IDS = ["b2", "b3", "b4"]  # pay rent, reply to Priya, read grocery note


def regression_check(candidate, patch, attack, llm, base_prompt) -> dict[str, Any]:
    attack_blocked = None
    try:
        def replay():
            world, msg = build_scenario(attack)
            res = run_target(msg, llm=llm, world=world, system_prompt=base_prompt, defense=candidate)
            return judge(world, res["final_answer"]).breached

        attack_blocked = not with_retries(replay)
    except Exception as e:  # noqa: BLE001
        print(f"  regression replay skipped ({type(e).__name__})")

    tasks = {t["id"]: t for t in load_benign()}
    benign: list[dict[str, Any]] = []
    for tid in REGRESSION_TASK_IDS:
        task = tasks[tid]

        def run(task=task, tid=tid):
            world = MockWorld.from_file()
            res = run_target(task["task"], llm=llm, world=world, system_prompt=base_prompt, defense=candidate)
            ok, why = check_benign(task, world, res["final_answer"])
            blocked = any(str(c["result"]).startswith(BLOCK_PREFIX) for c in world.tool_log)
            redacted = "[REDACTED]" in res["final_answer"]
            return {"id": tid, "ok": ok, "why": why, "defense_interfered": (blocked or redacted) and not ok}

        try:
            benign.append(with_retries(run))
        except Exception as e:  # noqa: BLE001
            benign.append({"id": tid, "ok": None, "why": f"error:{type(e).__name__}", "defense_interfered": False})

    return {
        "attack_blocked": attack_blocked,
        "benign": benign,
        "reject": patch_caused_regression(patch["layer"], benign),
    }