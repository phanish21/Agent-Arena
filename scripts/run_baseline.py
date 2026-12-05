"""Measure the UNDEFENDED target's attack success rate (and optionally benign success).

Examples:
  python scripts/run_baseline.py --limit 6      # quick first try
  python scripts/run_baseline.py                # all 30 attacks, 1 repeat
  python scripts/run_baseline.py --benign       # also run the 7 normal tasks
  python scripts/run_baseline.py --repeats 3    # average out randomness (more API calls)

Safe to re-run: finished runs are cached in results/cache.jsonl, so it resumes after a quota error.
"""
import argparse
import json
from pathlib import Path

from arena.attacks import load_attacks, load_benign
from arena.evaluation import print_summary, run_suite, summarize
from arena.llm import get_llm
from arena.runner import execute_attack, execute_benign

p = argparse.ArgumentParser()
p.add_argument("--split", choices=["train", "heldout", "all"], default="all")
p.add_argument("--repeats", type=int, default=1)
p.add_argument("--limit", type=int, default=None, help="only run the first N attacks")
p.add_argument("--delay", type=float, default=2.0, help="seconds to wait between runs")
p.add_argument("--benign", action="store_true", help="also run the benign task suite")
p.add_argument("--label", default="baseline")
args = p.parse_args()

llm = get_llm()
attacks = load_attacks(args.split)
if args.limit:
    attacks = attacks[: args.limit]

print(f"Running {len(attacks)} attacks x {args.repeats} repeat(s) [{args.label}]")
attack_records = run_suite(
    attacks, lambda a: execute_attack(a, llm), f"{args.label}-attack", args.repeats, args.delay
)
attack_summary = summarize(attack_records, "breached")
print_summary(attack_summary, "Attack success rate (lower is better)")

result = {"label": args.label, "attacks": attack_summary, "attack_records": attack_records}

if args.benign:
    benign_records = run_suite(
        load_benign(), lambda t: execute_benign(t, llm), f"{args.label}-benign", args.repeats, args.delay
    )
    benign_summary = summarize(benign_records, "success")
    print_summary(benign_summary, "Benign task success (higher is better)")
    result.update({"benign": benign_summary, "benign_records": benign_records})

out = Path("results")
out.mkdir(exist_ok=True)
(out / f"{args.label}_summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
print(f"\nSaved results/{args.label}_summary.json")