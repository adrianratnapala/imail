"""XDG-style path helpers for imail's on-disk layout.

See docs/requirements.md, "Storage and Secrets Layout". Reads the
standard XDG_*_HOME overrides so tests can redirect all of imail's state
into a tmp_path without touching a real home directory.
"""
from __future__ import annotations

import os
from pathlib import Path


def _xdg_dir(env_var: str, default: Path) -> Path:
    value = os.environ.get(env_var)
    return Path(value).expanduser() if value else default


def config_dir() -> Path:
    return _xdg_dir("XDG_CONFIG_HOME", Path.home() / ".config") / "imail"


def state_dir() -> Path:
    return _xdg_dir("XDG_STATE_HOME", Path.home() / ".local" / "state") / "imail"


def share_dir() -> Path:
    return _xdg_dir("XDG_DATA_HOME", Path.home() / ".local" / "share") / "imail"


def local_mailbox_dir() -> Path:
    return share_dir() / "mailbox"


def fetch_checkpoint_path() -> Path:
    return state_dir() / "fetch_checkpoint.json"


def fetch_log_path() -> Path:
    return state_dir() / "fetch.log"


def item_summary_dir() -> Path:
    return share_dir() / "summaries"


def process_log_path() -> Path:
    return state_dir() / "process.log"
