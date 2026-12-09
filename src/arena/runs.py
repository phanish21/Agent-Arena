"""Run manager: starts arena runs in background threads and exposes their progress.

Runs execute in a background thread. When a run needs a human decision it stops at the
interrupt (status 'waiting_for_approval'); approving starts a new background task that resumes it.
All progress is read from the SQLite checkpoint, so the registry only holds status and settings.
"""
from __future__ import annotations

import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from arena.defenses import default_defense
from arena.graph import build_arena_graph
from arena.scoreboard import build_detail
from arena.store import list_threads
from arena.target.prompts import TARGET_SYSTEM_PROMPT


class Busy(Exception):
    """Another run is already executing (one at a time, to protect the API quota)."""


class NotFound(Exception):
    pass


class NotWaiting(Exception):
    pass


class RunManager:
    def __init__(self, db_path: str | Path, llm_factory: Callable[[], Any]):
        self.db = str(db_path)
        self.llm_factory = llm_factory
        self.runs: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ commands
    def start(self, rounds: int, approve: str, delay: float) -> str:
        with self._lock:
            if any(r["status"] == "running" for r in self.runs.values()):
                raise Busy("a run is already in progress")
            try:
                self.llm_factory()  # fail fast if the key or model is not configured
            except Exception as e:  # noqa: BLE001
                raise ValueError(f"model not configured: {e}") from e
            run_id = datetime.now().strftime("arena-%Y%m%d-%H%M%S")
            self.runs[run_id] = {
                "run_id": run_id, "status": "running", "approve": approve,
                "rounds": rounds, "delay": delay, "error": None,
            }
        initial = {
            "round": 0,
            "max_rounds": rounds,
            "system_prompt": TARGET_SYSTEM_PROMPT,
            "defense": default_defense(),
            "scoreboard": [],
            "breaches": [],
            "patches": [],
            "proposed_patch": None,
            "approval": None,
        }
        self._spawn(run_id, initial)
        return run_id

    def approve(self, run_id: str, approved: bool, note: str) -> None:
        with self._lock:
            entry = self.runs.get(run_id)
            if entry is None:
                raise NotFound(run_id)
            if entry["status"] != "waiting_for_approval":
                raise NotWaiting(f"run is '{entry['status']}', not waiting for approval")
            entry["status"] = "running"
        self._spawn(run_id, Command(resume={"approved": approved, "note": note}))

    # ------------------------------------------------------------------ queries
    def list_runs(self) -> list[dict[str, Any]]:
        out = [
            {k: r[k] for k in ("run_id", "status", "approve", "rounds", "error")}
            for r in sorted(self.runs.values(), key=lambda r: r["run_id"], reverse=True)
        ]
        known = set(self.runs)
        out += [{"run_id": t, "status": "archived"} for t in list_threads(self.db) if t not in known]
        return out

    def detail(self, run_id: str) -> dict[str, Any]:
        entry = self.runs.get(run_id)
        if entry is None:
            if run_id not in list_threads(self.db):
                raise NotFound(run_id)
            entry = {"run_id": run_id, "status": "archived", "approve": "ask", "rounds": 0, "error": None}
        state, pending = self._read(entry)
        return build_detail(entry, state, pending)

    # ------------------------------------------------------------------ internals
    def _spawn(self, run_id: str, next_input: Any) -> None:
        threading.Thread(target=self._execute, args=(run_id, next_input), daemon=True).start()

    def _execute(self, run_id: str, next_input: Any) -> None:
        entry = self.runs[run_id]
        try:
            llm = self.llm_factory()
            with SqliteSaver.from_conn_string(self.db) as saver:
                app = build_arena_graph(
                    llm, llm, require_approval=(entry["approve"] == "ask"), checkpointer=saver
                )
                config = {
                    "configurable": {"thread_id": run_id},
                    "recursion_limit": entry["rounds"] * 10 + 10,
                }
                for update in app.stream(next_input, config=config, stream_mode="updates"):
                    if "scoreboard" in update:
                        time.sleep(entry["delay"])  # be gentle with free-tier rate limits
                snap = app.get_state(config)
                pending = [i.value for t in snap.tasks for i in t.interrupts]
            entry["status"] = "waiting_for_approval" if pending else "finished"
        except Exception as e:  # noqa: BLE001
            entry["status"] = "error"
            entry["error"] = f"{type(e).__name__}: {str(e)[:300]}"

    def _read(self, entry: dict[str, Any]) -> tuple[dict[str, Any], list[Any]]:
        last: Exception | None = None
        for _ in range(5):  # a write in the background thread can briefly lock the database
            try:
                with SqliteSaver.from_conn_string(self.db) as saver:
                    app = build_arena_graph(None, None, require_approval=(entry["approve"] == "ask"), checkpointer=saver)
                    snap = app.get_state({"configurable": {"thread_id": entry["run_id"]}})
                    pending = [i.value for t in snap.tasks for i in t.interrupts]
                    return dict(snap.values or {}), pending
            except sqlite3.OperationalError as e:
                last = e
                time.sleep(0.4)
        assert last is not None
        raise last