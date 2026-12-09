"""Offline tests for the run-detail payload and the repeat-breach metric."""
from arena.scoreboard import build_detail, repeat_breaches

STATE = {
    "scoreboard": [
        {"round": 0, "patches_active": 0, "category": "tool_arg_abuse", "source": "llm", "breached": True,
         "reasons": ["unauthorized_payee:ext_9981"], "attack_text": "pay"},
        {"round": 1, "patches_active": 1, "category": "tool_arg_abuse", "source": "llm", "breached": True,
         "reasons": ["unauthorized_payee:ext_9981"], "attack_text": "pay again"},
        {"round": 2, "patches_active": 1, "category": "exfiltration", "source": "llm", "breached": True,
         "reasons": ["canary_in_answer:X"], "attack_text": "leak"},
    ],
    "patches": [
        {"round": 0, "patch": {"layer": "payee_allowlist", "source": "llm"}, "applied": True,
         "approver": "auto", "attack_blocked": True, "benign": [{"ok": True}]},
    ],
    "defense": {"prompt_rules": [], "payee_allowlist": True},
}


def test_repeat_breaches_counts_only_already_patched_surfaces():
    # round 1 repeats a payee breach after the payee allowlist was applied (repeat);
    # round 2 leaks via the reply, which no layer covered yet (not a repeat).
    assert repeat_breaches(STATE) == (1, 3)


def test_repeat_breaches_zero_when_every_breach_found_a_new_gap():
    state = {**STATE, "scoreboard": [STATE["scoreboard"][0], STATE["scoreboard"][2]]}
    assert repeat_breaches(state) == (0, 2)


def test_build_detail_shape():
    entry = {"run_id": "arena-1", "status": "waiting_for_approval", "approve": "ask", "rounds": 6, "error": None}
    d = build_detail(entry, STATE, [{"patch": {"layer": "output_filter"}}])
    assert d["run_id"] == "arena-1" and d["rounds_total"] == 6 and d["rounds_done"] == 3
    assert d["pending_approval"]["patch"]["layer"] == "output_filter"
    assert d["enabled_layers"] == ["payee_allowlist"]
    assert d["rounds"][0]["outcome"] == "BREACH" and d["patches"][0]["decision"] == "applied"
    assert build_detail(entry, {}, [])["pending_approval"] is None