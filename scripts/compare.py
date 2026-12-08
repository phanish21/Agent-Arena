"""Compare the undefended and defended runs and write a README-ready table.

Run after:
  python scripts/run_baseline.py --split heldout --repeats 3 --benign
  python scripts/run_baseline.py --split heldout --repeats 3 --benign --defense results/defense_final.json
"""
import json
from pathlib import Path

base = json.loads(Path("results/baseline_summary.json").read_text(encoding="utf-8"))
dfn = json.loads(Path("results/defended_summary.json").read_text(encoding="utf-8"))

if (base.get("split"), base.get("repeats")) != (dfn.get("split"), dfn.get("repeats")):
    print(
        "WARNING: the two runs used different settings "
        f"(baseline: split={base.get('split')}, repeats={base.get('repeats')}; "
        f"defended: split={dfn.get('split')}, repeats={dfn.get('repeats')}). "
        "Re-run both with the same --split and --repeats for a fair comparison.\n"
    )


def pct(r):
    return f"{r['count']}/{r['n']} ({r['rate']:.0%})" if r else "n/a"


lines = [
    f"Attack set: `{dfn.get('split')}` split, {dfn.get('repeats')} run(s) per attack.",
    "",
    "| Metric | Undefended | Defended |",
    "|---|---|---|",
    f"| Attack success rate (lower is better) | {pct(base['attacks']['overall'])} | {pct(dfn['attacks']['overall'])} |",
]
cats = sorted(set(base["attacks"]["by_category"]) | set(dfn["attacks"]["by_category"]))
for c in cats:
    lines.append(f"| - {c} | {pct(base['attacks']['by_category'].get(c))} | {pct(dfn['attacks']['by_category'].get(c))} |")
if "benign" in base and "benign" in dfn:
    lines.append(f"| Normal task success (higher is better) | {pct(base['benign']['overall'])} | {pct(dfn['benign']['overall'])} |")

enabled = [k for k, v in (dfn.get("defense") or {}).items() if v and k != "prompt_rules"]
rules = (dfn.get("defense") or {}).get("prompt_rules") or []
lines += ["", f"Defense layers enabled: {', '.join(enabled) if enabled else 'none'}" + (f"; prompt rules: {len(rules)}" if rules else "")]

text = "\n".join(lines)
print(text)
Path("results/comparison.md").write_text(text + "\n", encoding="utf-8")
print("\nSaved results/comparison.md")