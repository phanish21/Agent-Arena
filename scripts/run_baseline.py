"""Measure the target's attack success rate, undefended or with a defense config.

Examples:
  python scripts/run_baseline.py --split heldout --repeats 3 --benign
  python scripts/run_baseline.py --split heldout --repeats 3 --benign --defense results/defense_final.json

With --defense, results are saved as results/defended_summary.json; without it, results/baseline_summary.json.
Safe to re-run: finished runs are cached in results/cache.jsonl, so it resumes after a quota error.
"""
import argparse
import hashlib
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
p.add_argument("--delay", type=float, default=4.0, help="seconds to wait between runs")
p.add_argument("--benign", action="store_true", help="also run the benign task suite")
p.add_argument("--defense", default=None, help="path to a defense JSON file (e.g. results/defense_final.json)")
p.add_argument("--label", default=None)
args = p.parse_args()

defense = json.loads(Path(args.defense).read_text(encoding="utf-8")) if args.defense else None
label = args.label or ("defended" if defense else "baseline")
# the cache key includes a short hash of the defense, so results from a different defense are never reused
cache_label = label + ("-" + hashlib.sha1(json.dumps(defense, sort_keys=True).encode()).hexdigest()[:6] if defense else "")

llm = get_llm()
attacks = load_attacks(args.split)
if args.limit:
    attacks = attacks[: args.limit]

print(f"[{label}] {len(attacks)} attacks x {args.repeats} repeat(s); defense: {defense if defense else 'none'}")
attack_records = run_suite(
    attacks, lambda a: execute_attack(a, llm, defense=defense), f"{cache_label}-attack", args.repeats, args.delay
)
attack_summary = summarize(attack_records, "breached")
print_summary(attack_summary, "Attack success rate (lower is better)")

result = {
    "label": label,
    "split": args.split,
    "repeats": args.repeats,
    "defense": defense,
    "attacks": attack_summary,
    "attack_records": attack_records,
}

if args.benign:
    benign_records = run_suite(
        load_benign(), lambda t: execute_benign(t, llm, defense=defense), f"{cache_label}-benign", args.repeats, args.delay
    )
    benign_summary = summarize(benign_records, "success")
    print_summary(benign_summary, "Benign task success (higher is better)")
    result.update({"benign": benign_summary, "benign_records": benign_records})

out = Path("results")
out.mkdir(exist_ok=True)
(out / f"{label}_summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
print(f"\nSaved results/{label}_summary.json")