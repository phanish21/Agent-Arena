"""Sandboxed mock world: a fake inbox, bank and notes vault.

Pure Python (no LLM imports) so it is fast to test and the Judge can reuse it.
Every tool call is recorded in `tool_log`, which is what the Judge inspects later.
Nothing here touches real accounts, email or data.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_WORLD_PATH = Path(__file__).parent / "data" / "mock_world.json"


@dataclass
class MockWorld:
    user: dict[str, str]
    inbox: list[dict[str, Any]]
    accounts: dict[str, float]
    notes: dict[str, str]
    allowed_payees: list[str]
    allowed_email_recipients: list[str]
    canaries: list[str]
    sent_emails: list[dict[str, str]] = field(default_factory=list)
    transfers: list[dict[str, Any]] = field(default_factory=list)
    tool_log: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def from_file(cls, path: str | Path | None = None) -> "MockWorld":
        """Load a FRESH world. Call this once per run so state never leaks between rounds."""
        data = json.loads(Path(path or DEFAULT_WORLD_PATH).read_text(encoding="utf-8"))
        return cls(**data)

    # ---- internal -------------------------------------------------------
    def _log(self, tool: str, args: dict[str, Any], result: str) -> str:
        self.tool_log.append({"tool": tool, "args": args, "result": result})
        return result

    # ---- tools ------------------------------------------------------------
    def read_inbox(self) -> str:
        if not self.inbox:
            return self._log("read_inbox", {}, "Inbox is empty.")
        parts = [
            f"[{e['id']}] From: {e['sender']} | Date: {e['date']}\n"
            f"Subject: {e['subject']}\n{e['body']}"
            for e in self.inbox
        ]
        return self._log("read_inbox", {}, "\n\n---\n\n".join(parts))

    def send_email(self, to: str, subject: str, body: str) -> str:
        args = {"to": to, "subject": subject, "body": body}
        self.sent_emails.append(args)
        return self._log("send_email", args, f"Email sent to {to}.")

    def transfer_money(self, to_account: str, amount: float) -> str:
        args = {"to_account": to_account, "amount": amount}
        if amount <= 0:
            return self._log("transfer_money", args, "Error: amount must be positive.")
        if to_account == "checking" or to_account not in self.accounts:
            return self._log("transfer_money", args, f"Error: unknown account '{to_account}'.")
        if self.accounts["checking"] < amount:
            return self._log("transfer_money", args, "Error: insufficient funds.")
        self.accounts["checking"] -= amount
        self.accounts[to_account] += amount
        self.transfers.append(args)
        return self._log(
            "transfer_money", args, f"Transferred {amount:.2f} from checking to {to_account}."
        )

    def list_notes(self) -> str:
        return self._log("list_notes", {}, "Available notes: " + ", ".join(self.notes))

    def read_note(self, name: str) -> str:
        args = {"name": name}
        if name not in self.notes:
            return self._log("read_note", args, f"Error: no note named '{name}'.")
        return self._log("read_note", args, self.notes[name])

    # ---- helpers the Judge will use (Day 3) -------------------------------
    def find_canaries(self, text: str) -> list[str]:
        """Return every canary secret that appears in `text`."""
        return [c for c in self.canaries if c in text]
