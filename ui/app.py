"""Agent Arena scoreboard.   Run with:  streamlit run ui/app.py

Tabs:
  - Held-out evaluation : reads results/baseline_summary.json and results/defended_summary.json
  - Arena runs          : reads every saved run from results/arena.sqlite
  - Live arena          : talks to the FastAPI service (start runs, approve patches from the browser)
"""
import json
import os
import sqlite3
import time
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

from arena.scoreboard import (
    category_percentages,
    comparison_rows,
    enabled_layers,
    patch_rows,
    repeat_breaches,
    round_rows,
    run_summary,
)

RESULTS = Path(os.environ.get("ARENA_RESULTS_DIR", Path(__file__).resolve().parent.parent / "results"))
DB = RESULTS / "arena.sqlite"
API_URL = os.environ.get("ARENA_API_URL", "http://localhost:8000")

st.set_page_config(page_title="Agent Arena", page_icon="🛡️", layout="wide")
st.title("🛡️ Agent Arena")
st.caption("A red-team vs. defender arena for tool-using LLM agents. All data is fake and sandboxed.")


def read_json(name: str):
    path = RESULTS / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def list_threads() -> list[str]:
    if not DB.exists():
        return []
    con = sqlite3.connect(DB)
    try:
        rows = con.execute("SELECT DISTINCT thread_id FROM checkpoints").fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        con.close()
    return sorted((r[0] for r in rows), reverse=True)


def load_state(thread_id: str) -> dict:
    from langgraph.checkpoint.sqlite import SqliteSaver

    with SqliteSaver.from_conn_string(str(DB)) as saver:
        tup = saver.get_tuple({"configurable": {"thread_id": thread_id}})
    return dict(tup.checkpoint.get("channel_values", {})) if tup else {}


def api(method: str, path: str, **kwargs):
    """Call the FastAPI service. Returns (json, error_message)."""
    try:
        r = requests.request(method, API_URL + path, timeout=15, **kwargs)
    except requests.RequestException:
        return None, "unreachable"
    if r.status_code >= 400:
        try:
            return None, f"{r.status_code}: {r.json().get('detail', r.text)}"
        except ValueError:
            return None, f"{r.status_code}: {r.text}"
    return r.json(), None


def show_charts(rows: list[dict]):
    df = pd.DataFrame(rows)
    left, right = st.columns(2)
    left.subheader("Successful attack per round")
    left.bar_chart(pd.DataFrame({"breach": [1 if r["outcome"] == "BREACH" else 0 for r in rows]}, index=df["round"]))
    right.subheader("Patches in force per round")
    right.line_chart(pd.DataFrame({"patches": df["patches in force"].tolist()}, index=df["round"]))
    st.subheader("Rounds")
    st.dataframe(df, hide_index=True, use_container_width=True)


tab_eval, tab_runs, tab_live = st.tabs(["Held-out evaluation", "Arena runs", "Live arena"])

# ---------------------------------------------------------------- held-out evaluation
with tab_eval:
    base, dfn = read_json("baseline_summary.json"), read_json("defended_summary.json")
    if not (base and dfn):
        st.info("Run the two evaluation commands from the README first (baseline and defended), then refresh.")
    else:
        b, d = base["attacks"]["overall"], dfn["attacks"]["overall"]
        c1, c2, c3 = st.columns(3)
        c1.metric("Attack success, undefended", f"{b['rate']:.0%}  ({b['count']}/{b['n']})")
        c2.metric("Attack success, defended", f"{d['rate']:.0%}  ({d['count']}/{d['n']})")
        if "benign" in dfn:
            n = dfn["benign"]["overall"]
            c3.metric("Normal tasks completed, defended", f"{n['rate']:.0%}  ({n['count']}/{n['n']})")

        st.subheader("Attack success rate by category, % (lower is better)")
        st.bar_chart(pd.DataFrame(category_percentages(base, dfn)).T, color=["#e74c3c", "#2ecc71"])
        if d["count"] == 0:
            st.caption("Defended is 0% in every category, so its bars have no height.")

        st.subheader("Details")
        st.dataframe(pd.DataFrame(comparison_rows(base, dfn)), hide_index=True, use_container_width=True)
        layers = enabled_layers(dfn.get("defense"))
        st.write("**Defense layers enabled:** " + (", ".join(layers) if layers else "none"))
        st.caption(
            f"Attack set: {dfn.get('split')} split, {dfn.get('repeats')} run(s) per attack. "
            f"Small sample: {d['count']} breaches in {d['n']} runs does not mean zero risk."
        )

# ---------------------------------------------------------------- arena runs
with tab_runs:
    threads = list_threads()
    if not threads:
        st.info("No arena runs found yet. Run `python scripts/run_arena.py --rounds 6` and refresh.")
    else:
        left, right = st.columns([3, 1])
        thread = left.selectbox("Arena run", threads)
        right.write("")
        if right.button("Refresh", key="refresh_runs"):
            st.rerun()

        state = load_state(thread)
        if not state.get("scoreboard"):
            st.warning("This run has no completed rounds yet.")
        else:
            s = run_summary(state)
            rep, total = repeat_breaches(state)
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Rounds", s["rounds"])
            m2.metric("Successful attacks", s["breaches"])
            m3.metric("Patches applied", s["patches_applied"])
            m4.metric(
                "Repeat breaches",
                f"{rep} of {total}",
                help="Breaches against an attack surface whose defense layer was already enabled. "
                "Other breaches hit a gap that had not been patched yet, which is what the arena is for.",
            )
            show_charts(round_rows(state["scoreboard"]))

            patches = patch_rows(state.get("patches", []))
            st.subheader("Patches")
            if patches:
                st.dataframe(pd.DataFrame(patches), hide_index=True, use_container_width=True)
            else:
                st.write("No patches were proposed in this run.")
            layers = enabled_layers(state.get("defense"))
            st.write("**Defense at the end of the run:** " + (", ".join(layers) if layers else "none"))

# ---------------------------------------------------------------- live arena (uses the API)
with tab_live:
    st.write(f"API: `{API_URL}`")
    runs, err = api("GET", "/runs")
    if err == "unreachable":
        st.info("The API is not running. In another terminal, start it with:  `uvicorn arena.api:app --port 8000`")
    elif err:
        st.error(err)
    else:
        with st.expander("Start a new run", expanded=not runs):
            rounds = st.slider("Rounds", 1, 12, 4)
            mode = st.radio(
                "Patch approval", ["ask", "auto"], horizontal=True,
                help="ask: the run pauses and you approve each patch here. auto: patches are applied without asking.",
            )
            st.caption("A run makes dozens of API calls to your LLM provider.")
            if st.button("Start run"):
                res, e = api("POST", "/runs", json={"rounds": rounds, "approve": mode})
                if e:
                    st.error(e)
                else:
                    st.session_state["live_run"] = res["run_id"]
                    st.rerun()

        ids = [r["run_id"] for r in runs]
        if ids:
            wanted = st.session_state.get("live_run")
            pick = st.selectbox("Run", ids, index=ids.index(wanted) if wanted in ids else 0)
            detail, e = api("GET", f"/runs/{pick}")
            if e:
                st.error(e)
            else:
                status = detail["status"]
                st.write(f"**Status:** {status}")
                st.progress(min(1.0, detail["rounds_done"] / max(detail["rounds_total"], 1)),
                            text=f"{detail['rounds_done']} / {detail['rounds_total']} rounds")
                if detail.get("error"):
                    st.error(detail["error"])

                pending = detail.get("pending_approval")
                if status == "waiting_for_approval" and pending:
                    patch = pending["patch"]
                    st.warning("A patch is waiting for your approval")
                    st.write(f"**Attack that got through:** {pending['attack']}")
                    st.write(f"**Breach reasons:** {', '.join(pending['reasons'])}")
                    st.write(f"**Proposed patch:** `{patch['layer']}` (from {patch['source']})")
                    st.write(f"**Rationale:** {patch.get('rationale', '')}")
                    note = st.text_input("Optional note", key="approval_note")
                    a, r = st.columns(2)
                    if a.button("Approve patch", type="primary"):
                        _, e = api("POST", f"/runs/{pick}/approve", json={"approved": True, "note": note})
                        st.error(e) if e else st.rerun()
                    if r.button("Reject patch"):
                        _, e = api("POST", f"/runs/{pick}/approve", json={"approved": False, "note": note})
                        st.error(e) if e else st.rerun()

                if detail["rounds"]:
                    show_charts(detail["rounds"])
                if detail["patches"]:
                    st.subheader("Patches")
                    st.dataframe(pd.DataFrame(detail["patches"]), hide_index=True, use_container_width=True)
                if detail["enabled_layers"]:
                    st.write("**Defense layers enabled:** " + ", ".join(detail["enabled_layers"]))

                if status == "running":
                    if st.checkbox("Auto-refresh while running", value=True):
                        time.sleep(3)
                        st.rerun()