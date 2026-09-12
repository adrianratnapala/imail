"""Atomic file writes: write-to-temp-then-replace.

Used everywhere imail persists state to a single file -- the Fetch
Checkpoint, the Local Mailbox, the Item Summary store -- so a crash never
leaves a half-written file behind. Content format (JSON or otherwise) is
entirely the caller's business; this only knows about text and paths.
"""
from __future__ import annotations

from pathlib import Path


def write_text_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(content)
    tmp_path.replace(path)  # atomic on POSIX: never leaves a half-written file
