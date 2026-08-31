"""FETCHING: pulls whitelisted Mail Items into the Local Mailbox.

See docs/requirements.md, "Formal Pipeline and Definitions" and "Provider
Integration: Fastmail", for what this stage is required to do. This
module has no way to be run against real Fastmail without a live scoped
API token, so it has not been exercised end-to-end against a real
Provider -- see tests/ for what has been verified with a mocked JMAP
transport and a fake JMAPClientProtocol, and the local-testing-options
discussion for how to close that gap.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from imail.checkpoint import load_checkpoint, save_checkpoint
from imail.config import load_config
from imail.jmap import JMAPClient, JMAPClientProtocol
from imail.local_mailbox import write_mail_item

logger = logging.getLogger("imail.fetch")


@dataclass(frozen=True)
class FetchResult:
    candidates: int
    fetched: int


def run(client: JMAPClientProtocol, label: str, mailbox_dir: Path | None = None) -> FetchResult:
    """One FETCHING run.

    Raises on the first failure and does not catch it -- per the
    halt-rather-than-retry REQ, a failed run just stops, leaving the
    Checkpoint at the last Mail Item successfully written. The next run
    (scheduled or manual) picks up from there.
    """
    checkpoint = load_checkpoint()
    ids = client.query_whitelisted_ids(label=label, after=checkpoint.last_received_at)
    fetched = 0
    for email_id in ids:
        item = client.get_email(email_id)
        write_mail_item(item, directory=mailbox_dir)
        checkpoint = checkpoint.advance(received_at=item.received_at, email_id=item.id)
        save_checkpoint(checkpoint)
        fetched += 1
    return FetchResult(candidates=len(ids), fetched=fetched)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        config = load_config()
        client = JMAPClient(session_url=config.jmap_session_url, token=config.token)
        client.discover()
        result = run(client, label=config.whitelist_label)
    except Exception:
        logger.exception("FETCHING run failed")
        return 1
    logger.info(
        "FETCHING run complete: fetched %d/%d candidate Mail Items",
        result.fetched,
        result.candidates,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
