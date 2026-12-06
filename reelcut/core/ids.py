"""Stable ids for project items."""

import secrets


def new_id(prefix: str) -> str:
    """A fresh id such as clip_1a2b3c4d."""
    return f"{prefix}_{secrets.token_hex(4)}"
