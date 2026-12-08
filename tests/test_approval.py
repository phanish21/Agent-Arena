"""Offline tests for the human-approval step. No API key needed."""
import pytest

from arena.routing import parse_decision, route_after_approval


def test_parse_decision_variants():
    assert parse_decision({"approved": True, "note": "ok"}) == {"approved": True, "note": "ok"}
    assert parse_decision({"approved": False})["approved"] is False
    assert parse_decision("yes")["approved"] is True
    assert parse_decision("no")["approved"] is False
    assert parse_decision(True)["approved"] is True
    assert parse_decision(None)["approved"] is False


def test_route_after_approval():
    assert route_after_approval({"approval": {"approved": True}}) == "regression"
    assert route_after_approval({"approval": {"approved": False}}) == "scoreboard"
    assert route_after_approval({}) == "scoreboard"


def test_graph_compiles_with_and_without_approval():
    pytest.importorskip("langgraph")
    from langgraph.checkpoint.memory import InMemorySaver

    from arena.graph import build_arena_graph

    with_approval = build_arena_graph(None, None, require_approval=True, checkpointer=InMemorySaver())
    without = build_arena_graph(None, None, require_approval=False)
    assert "approval" in with_approval.get_graph().nodes
    assert "approval" not in without.get_graph().nodes