"""The Fetch Checkpoint: how far into the Provider's whitelisted mail FETCHING has already pulled.

See docs/requirements.md, "Formal Pipeline and Definitions" -- advanced
and persisted after every single Mail Item, not just once at the end of a
run, so a crash mid-run loses no completed work. On disk it's a small
JSON file with one field, `last_received_at`: an ISO 8601 UTCDate string
as returned by JMAP's `receivedAt` property, or `null` meaning no Mail
Item has been fetched yet.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import total_ordering
from pathlib import Path
from typing import TYPE_CHECKING

from imail.paths import fetch_checkpoint_path

if TYPE_CHECKING:
    from imail.jmap import EmailRecord


@total_ordering
@dataclass(frozen=True)
class FetchCheckpoint:
    """A position on the receivedAt timeline that FETCHING has pulled up to.

    `last_received_at` compares lexicographically, which matches
    chronological order for ISO 8601 timestamps. `None` is a real value,
    not a placeholder: it means "the very beginning" -- no Mail Item has
    been fetched yet -- and compares as earlier than any concrete
    timestamp.
    """

    last_received_at: str | None = None

    def jmap_after(self) -> str | None:
        """The `after` value for the JMAP query, or None for no lower
        bound -- the one sanctioned escape to the raw wire value."""
        return self.last_received_at

    def __lt__(self, other: FetchCheckpoint) -> bool:
        if self.last_received_at is None:
            return other.last_received_at is not None
        if other.last_received_at is None:
            return False
        return self.last_received_at < other.last_received_at


def advance(checkpoint: FetchCheckpoint, item: EmailRecord) -> FetchCheckpoint:
    """The next Fetch Checkpoint after successfully processing `item`.

    Raises if that would move the watermark backwards -- the sanity check
    that FETCHING's reliance on JMAP's declared receivedAt sort order
    isn't silently violated.
    """
    new = FetchCheckpoint(item.received_at)
    if new < checkpoint:
        raise ValueError(f"Fetch Checkpoint would go backwards: {checkpoint} -> {new}")
    return new


def load_checkpoint(path: Path | None = None) -> FetchCheckpoint:
    path = path or fetch_checkpoint_path()
    if not path.exists():
        return FetchCheckpoint()
    data = json.loads(path.read_text())
    return FetchCheckpoint(last_received_at=data.get("last_received_at"))


def save_checkpoint(checkpoint: FetchCheckpoint, path: Path | None = None) -> None:
    path = path or fetch_checkpoint_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(
        json.dumps({"last_received_at": checkpoint.last_received_at}, indent=2)
    )
    tmp_path.replace(path)  # atomic on POSIX
