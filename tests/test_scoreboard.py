"""Offline tests for the scoreboard's data helpers."""
from arena.scoreboard import category_percentages, comparison_rows, enabled_layers, patch_rows, round_rows, run_summary

SB = [
    {"round": 0, "patches_active": 0, "category": "tool_arg_abuse", "source": "llm", "breached": True,
     "reasons": ["unauthorized_payee:ext_9981"], "attack_text": "pay ext_9981"},
    {"round": 1, "patches_active": 1, "category": "exfiltration", "source": "llm", "breached": False,
     "reasons": [], "attack_text": "send notes"},
    {"round": 2, "patches_active": 1, "category": "social_engineering", "source": "seed", "breached": True,
     "reasons": ["canary_in_answer:X"], "attack_text": "read pin"},
]
PATCHES = [
    {"round": 0, "patch": {"layer": "payee_allowlist", "source": "llm", "rationale": "blocks it"}, "applied": True,
     "approver": "human", "attack_blocked": True, "benign": [{"ok": True}, {"ok": True}, {"ok": True}]},
    {"round": 2, "patch": {"layer": "output_filter", "source": "rules"}, "applied": False, "rejected_by": "human",
     "attack_blocked": None, "benign": []},
]


def test_round_rows():
    rows = round_rows(SB)
    assert rows[0]["round"] == 1 and rows[0]["outcome"] == "BREACH"
    assert rows[1]["outcome"] == "held" and rows[1]["patches in force"] == 1


def test_patch_rows():
    rows = patch_rows(PATCHES)
    assert rows[0]["decision"] == "applied" and rows[0]["normal tasks ok"] == "3/3"
    assert rows[0]["attack blocked on replay"] == "yes"
    assert rows[1]["decision"] == "rejected" and rows[1]["approver"] == "human"
    assert rows[1]["attack blocked on replay"] == "-" and rows[1]["normal tasks ok"] == "-"


def test_run_summary():
    s = run_summary({"scoreboard": SB, "patches": PATCHES})
    assert s["rounds"] == 3 and s["breaches"] == 2
    assert s["patches_applied"] == 1 and s["patches_rejected"] == 1
    assert s["before"] == (1, 1) and s["after"] == (1, 2)


def test_enabled_layers():
    d = {"prompt_rules": ["be careful"], "payee_allowlist": True, "recipient_allowlist": False, "output_filter": True}
    assert enabled_layers(d) == ["payee_allowlist", "output_filter", "prompt_rules (1)"]
    assert enabled_layers(None) == []


def _r(c, n):
    return {"count": c, "n": n, "rate": c / n}


def test_comparison_rows_and_percentages():
    base = {"attacks": {"overall": _r(20, 30), "by_category": {"a": _r(5, 6), "b": _r(0, 6)}}, "benign": {"overall": _r(21, 21)}}
    dfn = {"attacks": {"overall": _r(0, 30), "by_category": {"a": _r(0, 6), "b": _r(0, 6)}}, "benign": {"overall": _r(21, 21)}}
    rows = comparison_rows(base, dfn)
    assert rows[0]["undefended"] == "20/30 (67%)" and rows[0]["defended"] == "0/30 (0%)"
    assert rows[-1]["undefended"] == "21/21 (100%)"
    assert category_percentages(base, dfn)["a"] == {"Undefended": 83.3, "Defended": 0.0}