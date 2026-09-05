"""The Fetch Checkpoint: how far into the Provider's whitelisted mail FETCHING has already pulled.

See docs/requirements.md, "Formal Pipeline and Definitions" -- advanced
and persisted after every single Mail Item, not just once at the end of a
run, so a crash mid-run loses no completed work. On disk it's a small
JSON file with two fields: `last_received_at`, an ISO 8601 UTCDate string
as returned by JMAP's `receivedAt` property (or `null` meaning no Mail
Item has been fetched yet), and `seen_ids_at_last_received_at`, the ids
of every Mail Item already processed at that exact timestamp.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from imail.paths import fetch_checkpoint_path

if TYPE_CHECKING:
    from imail.jmap import EmailRecord


@dataclass(frozen=True)
class FetchCheckpoint:
    """A position on the receivedAt timeline that FETCHING has pulled up to.

    `None` for `last_received_at` is a real value, not a placeholder: it
    means "the very beginning" -- no Mail Item has been fetched yet.

    `seen_ids_at_last_received_at` exists because Fastmail's JMAP `after`
    filter is inclusive (receivedAt >= after, confirmed against the real
    server -- not strictly >, as the naive reading of "received after
    this date" would suggest): the Mail Item that set the current
    watermark always matches the next query too. Tracking which ids were
    already seen at that exact timestamp lets query_label filter them back
    out client-side, since JMAP's Email/query filter has no "exclude these
    ids" condition to ask the server to do it for us. This also correctly
    handles several Mail Items sharing one identical timestamp -- the
    original reason this field is a set, not a single id.
    """

    last_received_at: str | None = None
    seen_ids_at_last_received_at: frozenset[str] = frozenset()

    def jmap_after(self) -> str | None:
        """The `after` value for the JMAP query, or None for no lower
        bound -- the one sanctioned escape to the raw wire value."""
        return self.last_received_at


def advance(checkpoint: FetchCheckpoint, item: EmailRecord) -> FetchCheckpoint:
    """The next Fetch Checkpoint after successfully processing `item`.

    Raises if that would move the watermark backwards -- the sanity check
    that FETCHING's reliance on JMAP's declared receivedAt sort order
    isn't silently violated. Accumulates into
    `seen_ids_at_last_received_at` when `item` shares the checkpoint's
    current timestamp exactly, or starts a fresh set otherwise.
    """
    if checkpoint.last_received_at is not None and item.received_at < checkpoint.last_received_at:
        raise ValueError(
            f"Fetch Checkpoint would go backwards: "
            f"{checkpoint.last_received_at} -> {item.received_at}"
        )
    if item.received_at == checkpoint.last_received_at:
        seen_ids = checkpoint.seen_ids_at_last_received_at | {item.id}
    else:
        seen_ids = frozenset({item.id})
    return FetchCheckpoint(last_received_at=item.received_at, seen_ids_at_last_received_at=seen_ids)


def load_checkpoint(path: Path | None = None) -> FetchCheckpoint:
    path = path or fetch_checkpoint_path()
    if not path.exists():
        return FetchCheckpoint()
    data = json.loads(path.read_text())
    return FetchCheckpoint(
        last_received_at=data.get("last_received_at"),
        seen_ids_at_last_received_at=frozenset(data.get("seen_ids_at_last_received_at", [])),
    )


def save_checkpoint(checkpoint: FetchCheckpoint, path: Path | None = None) -> None:
    path = path or fetch_checkpoint_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(
        json.dumps(
            {
                "last_received_at": checkpoint.last_received_at,
                "seen_ids_at_last_received_at": sorted(checkpoint.seen_ids_at_last_received_at),
            },
            indent=2,
        )
    )
    tmp_path.replace(path)  # atomic on POSIX
