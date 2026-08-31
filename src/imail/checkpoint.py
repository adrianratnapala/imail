"""The Fetch Checkpoint: how far into the Provider's whitelisted mail FETCHING has already pulled.

See docs/requirements.md, "Formal Pipeline and Definitions" -- advanced
and persisted after every single Mail Item, not just once at the end of a
run, so a crash mid-run loses no completed work.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path

from imail.paths import fetch_checkpoint_path


@dataclass(frozen=True)
class FetchCheckpoint:
    last_received_at: str | None = None
    last_id: str | None = None

    def advance(self, received_at: str, email_id: str) -> "FetchCheckpoint":
        return replace(self, last_received_at=received_at, last_id=email_id)


def load_checkpoint(path: Path | None = None) -> FetchCheckpoint:
    path = path or fetch_checkpoint_path()
    if not path.exists():
        return FetchCheckpoint()
    data = json.loads(path.read_text())
    return FetchCheckpoint(
        last_received_at=data.get("last_received_at"), last_id=data.get("last_id")
    )


def save_checkpoint(checkpoint: FetchCheckpoint, path: Path | None = None) -> None:
    path = path or fetch_checkpoint_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(
        json.dumps(
            {
                "last_received_at": checkpoint.last_received_at,
                "last_id": checkpoint.last_id,
            },
            indent=2,
        )
    )
    tmp_path.replace(path)  # atomic on POSIX
