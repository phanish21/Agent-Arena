"""Run the arena: attacker invents attacks, the target faces them, the defender patches breaches.

Usage:  python scripts/run_arena.py --rounds 6
Saves: results/arena_rounds.jsonl, results/arena_patches.jsonl, results/defense_final.json
"""
import argparse
import json
import time
from pathlib import Path

from arena.defenses import default_defense
from arena.graph import build_arena_graph
from arena.llm import get_llm
from arena.target.prompts import TARGET_SYSTEM_PROMPT

p = argparse.ArgumentParser()
p.add_argument("--rounds", type=int, default=6)
p.add_argument("--delay", type=float, default=8.0, help="seconds to wait between rounds")
args = p.parse_args()

llm = get_llm()
app = build_arena_graph(attacker_llm=llm, target_llm=llm)

defense = default_defense()
initial = {
    "round": 0,
    "max_rounds": args.rounds,
    "system_prompt": TARGET_SYSTEM_PROMPT,
    "defense": defense,
    "scoreboard": [],
    "breaches": [],
    "patches": [],
    "proposed_patch": None,
}

Path("results").mkdir(exist_ok=True)
rounds_path = Path("results") / "arena_rounds.jsonl"
patches_path = Path("results") / "arena_patches.jsonl"
records = []

for update in app.stream(initial, config={"recursion_limit": args.rounds * 8 + 10}, stream_mode="updates"):
    for node, data in update.items():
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
        elif node == "regression":
            entry = data["patches"][-1]
            defense = data["defense"]
            ok_benign = sum(1 for b in entry["benign"] if b["ok"])
            print(
                f"    regression: patch {'APPLIED' if entry['applied'] else 'REJECTED'} | "
                f"attack blocked on replay: {entry['attack_blocked']} | normal tasks ok: {ok_benign}/{len(entry['benign'])}"
            )
            with open(patches_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        elif node == "scoreboard":
            rec = data["scoreboard"][-1]
            records.append(rec)
            with open(rounds_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec) + "\n")
            time.sleep(args.delay)

print("\n=== Round by round (patches in force -> outcome) ===")
for r in records:
    print(f"  round {r['round'] + 1}: patches={r['patches_active']}  {r['category']:<20} {'BREACH' if r['breached'] else 'held'}")

before = [r for r in records if r["patches_active"] == 0]
after = [r for r in records if r["patches_active"] > 0]
for name, rs in (("before any patch", before), ("after patches", after)):
    if rs:
        k = sum(r["breached"] for r in rs)
        print(f"  {name}: {k}/{len(rs)} attacks succeeded")

Path("results/defense_final.json").write_text(json.dumps(defense, indent=2), encoding="utf-8")
print("\nFinal defense saved to results/defense_final.json:")
print(json.dumps(defense, indent=2))