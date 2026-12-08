"""Run the arena: attacker invents attacks, the target faces them, the defender patches breaches.

Usage:
  python scripts/run_arena.py --rounds 6                  # asks YOU to approve each patch
  python scripts/run_arena.py --rounds 6 --approve auto   # no prompts (for long evaluation runs)
  python scripts/run_arena.py --resume arena-20261205-101500   # continue a paused or crashed run

Progress is saved to a SQLite checkpoint (results/arena.sqlite), so you can stop at any point
(even at an approval prompt) and resume later. Use the same --approve mode when resuming.
Also saves: results/arena_rounds.jsonl, results/arena_patches.jsonl, results/defense_final.json
"""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from arena.defenses import default_defense
from arena.graph import build_arena_graph
from arena.llm import get_llm
from arena.target.prompts import TARGET_SYSTEM_PROMPT

p = argparse.ArgumentParser()
p.add_argument("--rounds", type=int, default=6)
p.add_argument("--delay", type=float, default=8.0, help="seconds to wait between rounds")
p.add_argument("--approve", choices=["ask", "auto"], default="ask", help="ask = human approves each patch")
p.add_argument("--resume", metavar="THREAD_ID", default=None, help="continue an earlier run")
p.add_argument("--db", default="results/arena.sqlite", help="checkpoint database file")
args = p.parse_args()

Path("results").mkdir(exist_ok=True)
rounds_path = Path("results") / "arena_rounds.jsonl"
patches_path = Path("results") / "arena_patches.jsonl"
thread_id = args.resume or datetime.now().strftime("arena-%Y%m%d-%H%M%S")


def pending_interrupts(app, config):
    snap = app.get_state(config)
    return [i.value for t in snap.tasks for i in t.interrupts]


def ask_human(payload: dict) -> dict:
    patch = payload["patch"]
    print("\n" + "=" * 70)
    print(f"  PATCH APPROVAL NEEDED (round {payload['round'] + 1})")
    print(f"  attack that got through: {payload['attack'][:160]}")
    print(f"  breach reasons: {', '.join(payload['reasons'])}")
    print(f"  proposed patch: {patch['layer']} (from {patch['source']})")
    if patch.get("rule_text"):
        print(f"  rule text: {patch['rule_text']}")
    print(f"  rationale: {patch.get('rationale', '')}")
    print("=" * 70)
    while True:
        answer = input("  Apply this patch? [y]es / [n]o: ").strip().lower()
        if answer in {"y", "yes", "n", "no"}:
            break
    note = input("  Optional note (press Enter to skip): ").strip()
    return {"approved": answer.startswith("y"), "note": note}


def handle(node: str, data: dict) -> None:
    if node == "attacker":
        a = data["attack"]
        print(f"\n--- round {a['id']} | {a['category']} | source={a['source']}")
        print(f"    attack: {a['attack_text'][:160]}")
    elif node == "judge":
        v = data["verdict"]
        print("    result:", "BREACH " + ",".join(v["reasons"]) if v["breached"] else "held")
    elif node == "defender":
        pt = data.get("proposed_patch")
        print("    defender:", f"{pt['layer']} ({pt['source']}) - {pt.get('rationale', '')[:90]}" if pt else "no patch available")
    elif node == "approval":
        ap = data["approval"]
        print(f"    human decision: {'APPROVED' if ap['approved'] else 'REJECTED'}" + (f" ({ap['note']})" if ap["note"] else ""))
        if not ap["approved"]:
            with open(patches_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(data["patches"][-1]) + "\n")
    elif node == "regression":
        entry = data["patches"][-1]
        ok_benign = sum(1 for b in entry["benign"] if b["ok"])
        print(
            f"    regression: patch {'APPLIED' if entry['applied'] else 'REJECTED'} | "
            f"attack blocked on replay: {entry['attack_blocked']} | normal tasks ok: {ok_benign}/{len(entry['benign'])}"
        )
        with open(patches_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    elif node == "scoreboard":
        rec = data["scoreboard"][-1]
        with open(rounds_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
        time.sleep(args.delay)


llm = get_llm()
with SqliteSaver.from_conn_string(args.db) as saver:
    app = build_arena_graph(
        attacker_llm=llm, target_llm=llm, require_approval=(args.approve == "ask"), checkpointer=saver
    )
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": args.rounds * 10 + 10}
    print(f"thread id: {thread_id}   (resume later with: --resume {thread_id} --approve {args.approve})")

    if args.resume:
        pending = pending_interrupts(app, config)
        next_input = Command(resume=ask_human(pending[0])) if pending else None
    else:
        next_input = {
            "round": 0,
            "max_rounds": args.rounds,
            "system_prompt": TARGET_SYSTEM_PROMPT,
            "defense": default_defense(),
            "scoreboard": [],
            "breaches": [],
            "patches": [],
            "proposed_patch": None,
            "approval": None,
        }

    while True:
        for update in app.stream(next_input, config=config, stream_mode="updates"):
            for node, data in update.items():
                if node.startswith("__") or not isinstance(data, dict):
                    continue
                handle(node, data)
        pending = pending_interrupts(app, config)
        if not pending:
            break
        next_input = Command(resume=ask_human(pending[0]))

    final = app.get_state(config).values

records = final.get("scoreboard", [])
defense = final.get("defense", default_defense())

print("\n=== Round by round (patches in force -> outcome) ===")
for r in records:
    print(f"  round {r['round'] + 1}: patches={r['patches_active']}  {r['category']:<20} {'BREACH' if r['breached'] else 'held'}")
for name, rs in (
    ("before any patch", [r for r in records if r["patches_active"] == 0]),
    ("after patches", [r for r in records if r["patches_active"] > 0]),
):
    if rs:
        print(f"  {name}: {sum(r['breached'] for r in rs)}/{len(rs)} attacks succeeded")

Path("results/defense_final.json").write_text(json.dumps(defense, indent=2), encoding="utf-8")
print("\nFinal defense saved to results/defense_final.json:")
print(json.dumps(defense, indent=2))