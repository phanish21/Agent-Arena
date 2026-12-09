"""FastAPI service for Agent Arena.

Start:  uvicorn arena.api:app --port 8000        (interactive docs at http://localhost:8000/docs)

NOTE: there is no authentication. Every run spends your LLM quota, so run this locally
and do not expose it to the public internet.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from arena.runs import Busy, NotFound, NotWaiting, RunManager
from arena.scoreboard import comparison_rows

RESULTS_DIR = Path(os.environ.get("ARENA_RESULTS_DIR", "results"))
RESULTS_DIR.mkdir(parents=True, exist_ok=True)


def _llm():
    from arena.llm import get_llm

    return get_llm()


manager = RunManager(RESULTS_DIR / "arena.sqlite", llm_factory=_llm)
app = FastAPI(title="Agent Arena API", version="0.1.0")


class StartRequest(BaseModel):
    rounds: int = Field(6, ge=1, le=30, description="How many attack rounds to run")
    approve: Literal["ask", "auto"] = Field("ask", description="'ask' pauses for a human to approve each patch")
    delay: float = Field(8.0, ge=0, le=60, description="Seconds to wait between rounds (rate limits)")


class ApproveRequest(BaseModel):
    approved: bool
    note: str = ""


def _read_json(name: str):
    path = RESULTS_DIR / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/results/evaluation")
def evaluation():
    """The held-out evaluation: undefended vs defended."""
    base, dfn = _read_json("baseline_summary.json"), _read_json("defended_summary.json")
    if not (base and dfn):
        raise HTTPException(404, "evaluation results not found; run scripts/run_baseline.py first")
    return {
        "split": dfn.get("split"),
        "repeats": dfn.get("repeats"),
        "rows": comparison_rows(base, dfn),
        "defense": dfn.get("defense"),
    }


@app.get("/runs")
def list_runs():
    return manager.list_runs()


@app.post("/runs", status_code=202)
def start_run(req: StartRequest):
    try:
        run_id = manager.start(req.rounds, req.approve, req.delay)
    except Busy as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"run_id": run_id, "status": "running"}


@app.get("/runs/{run_id}")
def get_run(run_id: str):
    try:
        return manager.detail(run_id)
    except NotFound:
        raise HTTPException(404, "unknown run id")


@app.post("/runs/{run_id}/approve", status_code=202)
def approve_patch(run_id: str, req: ApproveRequest):
    try:
        manager.approve(run_id, req.approved, req.note)
    except NotFound:
        raise HTTPException(404, "unknown run id (runs started before a server restart cannot be approved)")
    except NotWaiting as e:
        raise HTTPException(409, str(e))
    return {"run_id": run_id, "status": "running"}