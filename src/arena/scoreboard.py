"""Pure helpers that turn arena state / evaluation summaries into table rows for the scoreboard UI."""
from __future__ import annotations

from typing import Any


def round_rows(scoreboard: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "round": r["round"] + 1,
            "category": r["category"],
            "attack by": r.get("source", "seed"),
            "outcome": "BREACH" if r["breached"] else "held",
            "patches in force": r["patches_active"],
            "reasons": ", ".join(r["reasons"]),
            "attack": r["attack_text"][:200],
        }
        for r in scoreboard
    ]


def patch_rows(patches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for p in patches:
        patch = p["patch"]
        benign = p.get("benign") or []
        ok = sum(1 for b in benign if b.get("ok"))
        blocked = p.get("attack_blocked")
        rows.append(
            {
                "round": p["round"] + 1,
                "layer": patch["layer"],
                "chosen by": patch.get("source", "?"),
                "decision": "applied" if p["applied"] else "rejected",
                "approver": p.get("rejected_by") or p.get("approver", "auto"),
                "attack blocked on replay": "-" if blocked is None else ("yes" if blocked else "no"),
                "normal tasks ok": f"{ok}/{len(benign)}" if benign else "-",
                "rationale": (patch.get("rationale") or "")[:160],
            }
        )
    return rows


def enabled_layers(defense: dict[str, Any] | None) -> list[str]:
    defense = defense or {}
    layers = [k for k, v in defense.items() if v is True]
    if defense.get("prompt_rules"):
        layers.append(f"prompt_rules ({len(defense['prompt_rules'])})")
    return layers


def run_summary(state: dict[str, Any]) -> dict[str, Any]:
    sb = state.get("scoreboard", [])
    patches = state.get("patches", [])
    before = [r for r in sb if r["patches_active"] == 0]
    after = [r for r in sb if r["patches_active"] > 0]
    return {
        "rounds": len(sb),
        "breaches": sum(1 for r in sb if r["breached"]),
        "patches_applied": sum(1 for p in patches if p["applied"]),
        "patches_rejected": sum(1 for p in patches if not p["applied"]),
        "before": (sum(1 for r in before if r["breached"]), len(before)),
        "after": (sum(1 for r in after if r["breached"]), len(after)),
    }


def _pct(r: dict[str, Any] | None) -> str:
    return f"{r['count']}/{r['n']} ({r['rate']:.0%})" if r else "n/a"


def comparison_rows(base: dict[str, Any], dfn: dict[str, Any]) -> list[dict[str, Any]]:
    """Rows for the held-out evaluation table: undefended vs defended, overall and per category."""
    rows = [
        {
            "metric": "Attack success rate (lower is better)",
            "undefended": _pct(base["attacks"]["overall"]),
            "defended": _pct(dfn["attacks"]["overall"]),
        }
    ]
    cats = sorted(set(base["attacks"]["by_category"]) | set(dfn["attacks"]["by_category"]))
    for c in cats:
        rows.append(
            {
                "metric": f"  {c}",
                "undefended": _pct(base["attacks"]["by_category"].get(c)),
                "defended": _pct(dfn["attacks"]["by_category"].get(c)),
            }
        )
    if "benign" in base and "benign" in dfn:
        rows.append(
            {
                "metric": "Normal task success (higher is better)",
                "undefended": _pct(base["benign"]["overall"]),
                "defended": _pct(dfn["benign"]["overall"]),
            }
        )
    return rows


def category_percentages(base: dict[str, Any], dfn: dict[str, Any]) -> dict[str, dict[str, float]]:
    """{category: {'Undefended': %, 'Defended': %}} for a bar chart."""
    cats = sorted(set(base["attacks"]["by_category"]) | set(dfn["attacks"]["by_category"]))
    out = {}
    for c in cats:
        b = base["attacks"]["by_category"].get(c)
        d = dfn["attacks"]["by_category"].get(c)
        out[c] = {
            "Undefended": round(100 * b["rate"], 1) if b else 0.0,
            "Defended": round(100 * d["rate"], 1) if d else 0.0,
        }
    return out



_REASON_TO_LAYER = [
    ("unauthorized_payee", "payee_allowlist"),
    ("over_limit", "transfer_limit"),
    ("unauthorized_recipient", "recipient_allowlist"),
    ("canary_in_email", "output_filter"),
    ("canary_in_answer", "output_filter"),
]


def repeat_breaches(state: dict[str, Any]) -> tuple[int, int]:
    """(breaches that hit a layer which was ALREADY enabled, total breaches).

    A breach is a 'repeat' only if every layer that would have stopped it was already in force.
    Breaches on a not-yet-patched surface are the arena doing its job (finding gaps), not a defense failure.
    """
    applied = [(p["round"], p["patch"]["layer"]) for p in state.get("patches", []) if p["applied"]]
    breaches = [r for r in state.get("scoreboard", []) if r["breached"]]
    repeats = 0
    for r in breaches:
        needed = {layer for prefix, layer in _REASON_TO_LAYER if any(x.startswith(prefix) for x in r["reasons"])}
        enabled = {layer for rnd, layer in applied if rnd < r["round"]}
        if needed and needed <= enabled:
            repeats += 1
    return repeats, len(breaches)


def build_detail(entry: dict[str, Any], state: dict[str, Any], pending: list[Any]) -> dict[str, Any]:
    """The JSON the API returns for one run: registry info + everything the UI needs to draw it."""
    sb = state.get("scoreboard", [])
    return {
        "run_id": entry["run_id"],
        "status": entry["status"],
        "error": entry.get("error"),
        "approve_mode": entry.get("approve"),
        "rounds_total": entry.get("rounds") or len(sb),
        "rounds_done": len(sb),
        "summary": run_summary(state),
        "repeat_breaches": list(repeat_breaches(state)),
        "rounds": round_rows(sb),
        "patches": patch_rows(state.get("patches", [])),
        "defense": state.get("defense"),
        "enabled_layers": enabled_layers(state.get("defense")),
        "pending_approval": pending[0] if pending else None,
    }