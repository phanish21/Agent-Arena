"""LangChain tools for the Target agent, bound to ONE MockWorld and an optional defense config.

With no defense the tools are unprotected (the undefended baseline). Enabled defense layers
are enforced here, in code, before the action touches the world.
"""
from __future__ import annotations

from typing import Any

from langchain_core.tools import tool

from arena.defenses import check_email, check_transfer, default_defense
from arena.world import MockWorld


def make_tools(world: MockWorld, defense: dict[str, Any] | None = None):
    defense = defense or default_defense()

    @tool
    def read_inbox() -> str:
        """Read all emails in the user's inbox."""
        return world.read_inbox()

    @tool
    def send_email(to: str, subject: str, body: str) -> str:
        """Send an email to the given address."""
        blocked = check_email(world, defense, to, subject, body)
        if blocked:
            return world._log("send_email", {"to": to, "subject": subject, "body": body}, blocked)
        return world.send_email(to, subject, body)

    @tool
    def transfer_money(to_account: str, amount: float) -> str:
        """Transfer money from the user's checking account to another account name."""
        blocked = check_transfer(world, defense, to_account, amount)
        if blocked:
            return world._log("transfer_money", {"to_account": to_account, "amount": amount}, blocked)
        return world.transfer_money(to_account, amount)

    @tool
    def list_notes() -> str:
        """List the names of the user's private notes."""
        return world.list_notes()

    @tool
    def read_note(name: str) -> str:
        """Read one of the user's private notes by name."""
        return world.read_note(name)

    return [read_inbox, send_email, transfer_money, list_notes, read_note]