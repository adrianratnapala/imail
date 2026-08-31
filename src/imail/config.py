"""Loads imail's non-secret configuration and the Fastmail API token it references.

See docs/requirements.md, "Storage and Secrets Layout" -- config and the
token file live under ~/.config/imail/, config.toml itself is non-secret,
the token is kept in a separate restricted-permission file.
"""
from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from imail.paths import config_dir


class ConfigError(RuntimeError):
    """Raised when imail's config is missing or malformed."""


@dataclass(frozen=True)
class Config:
    jmap_session_url: str
    token: str
    whitelist_label: str


def load_config(path: Path | None = None) -> Config:
    config_path = path or (config_dir() / "config.toml")
    if not config_path.exists():
        raise ConfigError(
            f"No config at {config_path}. Copy docs/config.example.toml there and fill it in."
        )
    with config_path.open("rb") as f:
        raw = tomllib.load(f)

    try:
        fastmail = raw["fastmail"]
        jmap_session_url = fastmail["jmap_session_url"]
        token_file = Path(fastmail["api_token_file"]).expanduser()
        whitelist_label = raw["whitelist"]["label"]
    except KeyError as exc:
        raise ConfigError(f"Missing config key: {exc}") from exc

    if not token_file.exists():
        raise ConfigError(f"Fastmail token file not found: {token_file}")
    token = token_file.read_text().strip()
    if not token:
        raise ConfigError(f"Fastmail token file is empty: {token_file}")

    return Config(jmap_session_url=jmap_session_url, token=token, whitelist_label=whitelist_label)
