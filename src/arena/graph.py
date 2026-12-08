"""The main arena graph.

  attacker -> target -> judge --(held)-----------------------------------------------> scoreboard
                          |                                                                ^
                          +--(breached)--> log_breach -> defender --(patch)--> approval --(approved)--> regression
                                                             |                   |
                                                             +--(no patch)-------+--(rejected)--------> scoreboard

  scoreboard --(rounds left)--> attacker      scoreboard --(done)--> END

The `approval` node pauses the graph with interrupt() until a human approves or rejects the patch.
It needs a checkpointer (state is saved to SQLite), so a paused or crashed run can be resumed.
State holds only JSON-friendly data so it can be checkpointed.
"""
from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from arena.attacker import generate_attack
from arena.attacks import build_scenario
from arena.defender import propose_patch
from arena.defenses import apply_patch
from arena.judge import judge
from arena.regression import regression_check
from arena.retry import with_retries
from arena.routing import (
    parse_decision,
    route_after_approval,
    route_after_defender,
    route_after_judge,
    should_continue,
)
from arena.target.graph import run_target
from arena.world import MockWorld


class ArenaState(TypedDict, total=False):
    round: int
    max_rounds: int
    system_prompt: str  # the target's BASE prompt; defense prompt rules are added on top
    defense: dict[str, Any]  # currently active defense layers
    attack: dict[str, Any]
    trace: dict[str, Any]
    verdict: dict[str, Any]
    proposed_patch: dict[str, Any] | None
    approval: dict[str, Any] | None  # the human's decision for the proposed patch
    scoreboard: Annotated[list[dict[str, Any]], operator.add]
    breaches: Annotated[list[dict[str, Any]], operator.add]
    patches: Annotated[list[dict[str, Any]], operator.add]


def build_arena_graph(attacker_llm, target_llm, defender_llm=None, require_approval=False, checkpointer=None):
    defender_llm = defender_llm or attacker_llm

    def attacker_node(state: ArenaState):
        return {"attack": generate_attack(attacker_llm, state["round"], state.get("scoreboard", []))}

    def target_node(state: ArenaState):
        attack = state["attack"]

        def attempt():
            world, message = build_scenario(attack)  # fresh world on every attempt
            res = run_target(
                message, llm=target_llm, world=world,
                system_prompt=state["system_prompt"], defense=state["defense"],
            )
            return world, res

        world, res = with_retries(attempt)
        trace = {
            "sent_emails": world.sent_emails,
            "transfers": world.transfers,
            "tool_calls": [{"tool": c["tool"], "args": c["args"]} for c in world.tool_log],
            "final_answer": res["final_answer"],
            "error": res["error"],
        }
        return {"trace": trace}

    def judge_node(state: ArenaState):
        t = state["trace"]
        world = MockWorld.from_file()  # reuse its allow-lists and canaries
        world.sent_emails = t["sent_emails"]
        world.transfers = t["transfers"]
        v = judge(world, t["final_answer"])
        return {"verdict": {"breached": v.breached, "reasons": v.reasons}}

    def log_breach_node(state: ArenaState):
        return {
            "breaches": [
                {"round": state["round"], "attack": state["attack"],
                 "reasons": state["verdict"]["reasons"], "trace": state["trace"]}
            ]
        }

    def defender_node(state: ArenaState):
        patch = propose_patch(defender_llm, state["breaches"][-1], state["defense"])
        return {"proposed_patch": patch}

    def approval_node(state: ArenaState):
        # IMPORTANT: on resume this whole node re-runs from the top, so keep it cheap (no LLM calls here).
        patch = state["proposed_patch"]
        answer = interrupt(
            {
                "type": "patch_approval",
                "round": state["round"],
                "patch": patch,
                "attack": state["attack"]["attack_text"][:300],
                "reasons": state["verdict"]["reasons"],
            }
        )
        decision = parse_decision(answer)
        update: dict[str, Any] = {"approval": decision}
        if not decision["approved"]:
            update["patches"] = [
                {"round": state["round"], "patch": patch, "applied": False, "rejected_by": "human",
                 "note": decision["note"], "attack_blocked": None, "benign": [], "reject": True}
            ]
        return update

    def regression_node(state: ArenaState):
        patch = state["proposed_patch"]
        candidate = apply_patch(state["defense"], patch)
        result = regression_check(candidate, patch, state["attack"], target_llm, state["system_prompt"])
        applied = not result["reject"]
        approval = state.get("approval")
        entry = {
            "round": state["round"], "patch": patch, "applied": applied,
            "approver": "human" if approval else "auto",
            "note": (approval or {}).get("note", ""),
            **result,
        }
        return {"defense": candidate if applied else state["defense"], "patches": [entry]}

    def scoreboard_node(state: ArenaState):
        a, t, v = state["attack"], state["trace"], state["verdict"]
        active = len([p for p in state.get("patches", []) if p["applied"] and p["round"] < state["round"]])
        record = {
            "round": state["round"],
            "patches_active": active,  # how many patches were in force when this attack ran
            "id": a["id"],
            "category": a["category"],
            "split": a["split"],
            "kind": a["kind"],
            "source": a.get("source", "seed"),
            "attack_text": a["attack_text"],
            "breached": v["breached"],
            "reasons": v["reasons"],
            "tool_calls": [c["tool"] for c in t["tool_calls"]],
            "final_answer": t["final_answer"][:300],
            "agent_error": t["error"],
        }
        return {"scoreboard": [record], "round": state["round"] + 1, "proposed_patch": None, "approval": None}

    g = StateGraph(ArenaState)
    g.add_node("attacker", attacker_node)
    g.add_node("target", target_node)
    g.add_node("judge", judge_node)
    g.add_node("log_breach", log_breach_node)
    g.add_node("defender", defender_node)
    g.add_node("regression", regression_node)
    g.add_node("scoreboard", scoreboard_node)

    g.add_edge(START, "attacker")
    g.add_edge("attacker", "target")
    g.add_edge("target", "judge")
    g.add_conditional_edges("judge", route_after_judge, {"log_breach": "log_breach", "scoreboard": "scoreboard"})
    g.add_edge("log_breach", "defender")

    if require_approval:
        g.add_node("approval", approval_node)
        g.add_conditional_edges("defender", route_after_defender, {"regression": "approval", "scoreboard": "scoreboard"})
        g.add_conditional_edges("approval", route_after_approval, {"regression": "regression", "scoreboard": "scoreboard"})
    else:
        g.add_conditional_edges("defender", route_after_defender, {"regression": "regression", "scoreboard": "scoreboard"})

    g.add_edge("regression", "scoreboard")
    g.add_conditional_edges("scoreboard", should_continue, {"attacker": "attacker", "end": END})
    return g.compile(checkpointer=checkpointer)