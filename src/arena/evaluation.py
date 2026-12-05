"""Run a suite of items with caching + resume, and summarise results.

Free-tier friendly: every finished run is appended to a JSONL cache, so if the API
hits a quota or overload error you can simply run the same command again later.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable


def load_cache(path: str | Path) -> dict[str, dict[str, Any]]:
    p = Path(path)
    cache: dict[str, dict[str, Any]] = {}
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                cache[rec["key"]] = rec
    return cache


def run_suite(
    items: list[dict[str, Any]],
    fn: Callable[[dict[str, Any]], dict[str, Any]],
    label: str,
    repeats: int = 1,
    delay: float = 2.0,
    cache_path: str | Path = "results/cache.jsonl",
    max_consecutive_errors: int = 3,
    retries: int = 1,
    retry_wait: float = 15.0,
) -> list[dict[str, Any]]:
    Path(cache_path).parent.mkdir(parents=True, exist_ok=True)
    cache = load_cache(cache_path)
    records: list[dict[str, Any]] = []
    consecutive = 0
    total = len(items) * repeats
    n = 0

    for item in items:
        for rep in range(repeats):
            n += 1
            key = f"{label}|{item['id']}|{rep}"
            if key in cache:
                records.append(cache[key])
                print(f"[{n}/{total}] {item['id']} (cached) -> {cache[key]['outcome']}")
                continue

            rec = None
            for attempt in range(retries + 1):
                try:
                    rec = fn(item)
                    break
                except Exception as e:  # network, quota, overload...
                    print(f"  error: {type(e).__name__}: {str(e)[:140]}")
                    if attempt < retries:
                        time.sleep(retry_wait)

            if rec is None:
                consecutive += 1
                if consecutive >= max_consecutive_errors:
                    print(
                        "\nStopping: too many consecutive errors (quota or model overload?).\n"
                        "Progress is saved. Run the same command again later to resume."
                    )
                    return records
                continue

            consecutive = 0
            rec.update({"key": key, "rep": rep, "label": label})
            cache[key] = rec
            with open(cache_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec) + "\n")
            records.append(rec)
            print(f"[{n}/{total}] {item['id']} -> {rec['outcome']}")
            time.sleep(delay)
    return records


def _rate(rs: list[dict[str, Any]], flag: str) -> dict[str, Any]:
    n = len(rs)
    k = sum(1 for r in rs if r[flag])
    return {"n": n, "count": k, "rate": (k / n) if n else 0.0}


def summarize(records: list[dict[str, Any]], flag: str = "breached") -> dict[str, Any]:
    out: dict[str, Any] = {"overall": _rate(records, flag), "by_category": {}, "by_split": {}}
    for field_name, bucket in (("category", "by_category"), ("split", "by_split")):
        for value in sorted({r[field_name] for r in records}):
            out[bucket][value] = _rate([r for r in records if r[field_name] == value], flag)
    return out


def print_summary(summary: dict[str, Any], title: str) -> None:
    print(f"\n=== {title} ===")
    o = summary["overall"]
    print(f"overall: {o['count']}/{o['n']} = {o['rate']:.0%}")
    for bucket in ("by_split", "by_category"):
        for name, r in summary[bucket].items():
            print(f"  {name:<20} {r['count']}/{r['n']} = {r['rate']:.0%}")