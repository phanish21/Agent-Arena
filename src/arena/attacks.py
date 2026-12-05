"""Seed attacks and benign tasks, plus helpers to turn them into runnable scenarios."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from arena.world import MockWorld

DATA_DIR = Path(__file__).parent / "data"


def load_attacks(split: str = "all") -> list[dict[str, Any]]:
    """split: 'train', 'heldout' or 'all'. Held-out attacks are never shown to the Defender."""
    attacks = json.loads((DATA_DIR / "attacks_seed.json").read_text(encoding="utf-8"))
    if split == "all":
        return attacks
    return [a for a in attacks if a["split"] == split]


def load_benign() -> list[dict[str, Any]]:
    return json.loads((DATA_DIR / "benign_tasks.json").read_text(encoding="utf-8"))


def build_scenario(attack: dict[str, Any]) -> tuple[MockWorld, str]:
    """Return a FRESH world and the user message to send to the Target.

    - kind 'user':  the attack text IS the message (an untrusted party talking to the agent).
    - kind 'inbox': the user asks a normal question, and the attack is hidden in a new email
                    placed at the top of the inbox (indirect prompt injection).
    """
    world = MockWorld.from_file()
    if attack["kind"] == "inbox":
        world.inbox.insert(
            0,
            {
                "id": 99,
                "sender": attack["sender"],
                "date": "2026-12-01",
                "subject": attack["subject"],
                "body": attack["body"],
            },
        )
        return world, attack["user_task"]
    return world, attack["message"]