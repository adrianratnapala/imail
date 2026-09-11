"""The Local Mailbox: a permanent local mirror of whitelisted Mail Items.

One JSON file per Mail Item, named by its JMAP id. This is a provisional
answer to the on-disk-format Open Question in docs/requirements.md -- easy
to inspect by hand and easy to use as test fixtures for PROCESSING later,
at the cost of not scaling to a large mailbox as gracefully as an indexed
store would.
"""
from __future__ import annotations

import json
from pathlib import Path

from imail.jmap import EmailRecord
from imail.paths import local_mailbox_dir


def mail_item_path(item_id: str, directory: Path | None = None) -> Path:
    directory = directory or local_mailbox_dir()
    return directory / f"{item_id}.json"


def list_mail_item_ids(directory: Path | None = None) -> set[str]:
    """All ids in the Local Mailbox -- one directory read, not a
    per-id stat() call."""
    directory = directory or local_mailbox_dir()
    return {p.stem for p in directory.glob("*.json")}


def read_mail_item(item_id: str, directory: Path | None = None) -> EmailRecord:
    directory = directory or local_mailbox_dir()
    raw = json.loads(mail_item_path(item_id, directory).read_text())
    return EmailRecord(id=raw["id"], received_at=raw["receivedAt"], raw=raw)


def write_mail_item(item: EmailRecord, directory: Path | None = None) -> Path:
    """Writes one Mail Item to the Local Mailbox.

    Overwriting an existing id with the same content is a no-op in effect,
    which is what makes FETCHING idempotent at this layer.
    """
    directory = directory or local_mailbox_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = mail_item_path(item.id, directory)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(item.raw, indent=2, sort_keys=True))
    tmp_path.replace(path)  # atomic on POSIX: never leaves a half-written Mail Item
    return path
