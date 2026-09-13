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

import argparse
import logging
import logging.handlers
import os
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from imail.checkpoint import advance, load_checkpoint, save_checkpoint
from imail.config import load_config
from imail.jmap import JMAPClient, JMAPClientProtocol
from imail.local_mailbox import write_mail_item
from imail.paths import fetch_log_path

logger = logging.getLogger("imail.fetch")


@dataclass(frozen=True)
class FetchResult:
    fetched: int


def run(
    client: JMAPClientProtocol,
    label: str,
    mailbox_dir: Path | None = None,
    write: bool = True,
    limit: int | None = None,
) -> FetchResult:
    """One FETCHING run.

    Raises on the first failure and does not catch it -- per the
    halt-rather-than-retry REQ, a failed run just stops, leaving the
    Checkpoint at the last Mail Item successfully written. The next run
    (scheduled or manual) picks up from there.

    write=False queries and prints results as usual but skips writing to
    the Local Mailbox and the Fetch Checkpoint entirely -- a dry run.

    limit caps how many candidate Mail Items this run processes, passed
    through to the query itself rather than trimmed after the fact. Capping
    still advances the Checkpoint up to the last item actually processed,
    so an uncapped (or differently-capped) next run picks up exactly where
    this one stopped.
    """
    checkpoint = load_checkpoint()
    cursor = client.query_label(label=label, checkpoint=checkpoint, limit=limit)
    fetched = 0
    for item in cursor:
        if write:
            write_mail_item(item, directory=mailbox_dir)
            checkpoint = advance(checkpoint, item)
            save_checkpoint(checkpoint)
        fetched += 1
        when = datetime.fromisoformat(item.received_at).strftime("%Y-%m-%d %H:%M")
        print(f"  [{fetched}/{cursor.total}] {when} {item.raw.get('subject', '(no subject)')}")
    return FetchResult(fetched=fetched)


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="imail-fetch",
        description="FETCHING: pull whitelisted Mail Items into the Local Mailbox.",
    )
    parser.add_argument(
        "--no-write",
        action="store_true",
        help="Query and print results without writing to the Local Mailbox or "
        "advancing the Fetch Checkpoint.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        metavar="N",
        help="Fetch at most N candidate Mail Items this run (default: no limit, fetch all).",
    )
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be a positive integer")

    level = os.environ.get("IMAIL_LOG_LEVEL", "INFO")
    log_path = fetch_log_path()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    file_handler = logging.handlers.TimedRotatingFileHandler(
        log_path, when="D", backupCount=7
    )
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.basicConfig(level=level, handlers=[file_handler])
    try:
        config = load_config()
        client = JMAPClient.connect(session_url=config.jmap_session_url, token=config.token)
        result = run(
            client, label=config.whitelist_label, write=not args.no_write, limit=args.limit
        )
    except Exception:
        logger.exception("FETCHING failed")
        print(f"FETCHING failed -- see {log_path} for details", file=sys.stderr)
        return 1
    if args.no_write:
        logger.info(
            "FETCHING complete (--no-write, nothing persisted): %d Mail Items found",
            result.fetched,
        )
    else:
        logger.info("FETCHING complete: fetched %d Mail Items", result.fetched)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
