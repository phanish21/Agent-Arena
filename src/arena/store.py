"""Read-only helpers for the SQLite checkpoint database."""
from __future__ import annotations

import sqlite3
from pathlib import Path


def list_threads(db: str | Path) -> list[str]:
    """Every run (thread id) saved in the checkpoint database, newest first."""
    db = Path(db)
    if not db.exists():
        return []
    con = sqlite3.connect(db)
    try:
        rows = con.execute("SELECT DISTINCT thread_id FROM checkpoints").fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        con.close()
    return sorted((r[0] for r in rows), reverse=True)