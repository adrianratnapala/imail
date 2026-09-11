"""The Item Summary store: one JSON file per Mail Item id.

Mirrors local_mailbox.py's format exactly, for the same reasons -- easy
to inspect by hand, and existence-per-id is exactly what PROCESSING's
memoization needs to check (see docs/requirements.md, "Formal Pipeline
and Definitions": a Mail Item counts as done exactly when its Item
Summary exists here).
"""
from __future__ import annotations

import json
from pathlib import Path

from imail.paths import item_summary_dir
from imail.summarize import ItemSummary


def item_summary_path(item_id: str, directory: Path | None = None) -> Path:
    directory = directory or item_summary_dir()
    return directory / f"{item_id}.json"


def has_item_summary(item_id: str, directory: Path | None = None) -> bool:
    return item_summary_path(item_id, directory).exists()


def list_item_summary_ids(directory: Path | None = None) -> set[str]:
    """All ids with an Item Summary -- one directory read, not a
    per-id stat() call. What PROCESSING's memoization scan should use
    for a bulk "what's done" check; has_item_summary() is for a single
    lookup, a different job."""
    directory = directory or item_summary_dir()
    return {p.stem for p in directory.glob("*.json")}


def write_item_summary(summary: ItemSummary, directory: Path | None = None) -> Path:
    """Writes one Item Summary.

    Overwriting an existing id with the same content is a no-op in
    effect, same idempotency trick local_mailbox.py uses.
    """
    directory = directory or item_summary_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = item_summary_path(summary.id, directory)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(
        json.dumps({"summary": summary.summary, "labels": summary.labels}, indent=2)
    )
    tmp_path.replace(path)  # atomic on POSIX: never leaves a half-written Item Summary
    return path
