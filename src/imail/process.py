"""PROCESSING: turns whitelisted Mail Items in the Local Mailbox into Item Summaries.

See docs/requirements.md, "Formal Pipeline and Definitions" and
"Security and Privacy of SUMMARIZATION" for what this stage is required
to do. Memoized, not checkpointed: a Mail Item counts as done exactly
when its Item Summary exists, so "what's left to do" is always
recomputed fresh from the Local Mailbox and the Item Summary store,
never tracked separately -- a crash or failure loses nothing already
persisted, and needs no special recovery step, just a next run.
"""
from __future__ import annotations

import argparse
import logging
import logging.handlers
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from imail.item_summary import list_item_summary_ids, write_item_summary
from imail.jmap import EmailRecord
from imail.local_mailbox import list_mail_item_ids, local_mailbox_dir, read_mail_item
from imail.paths import process_log_path
from imail.summarize import DummySummarizer, GeminiSummarizer, SummarizerProtocol

logger = logging.getLogger("imail.process")

MIN_BATCH_SIZE = 5
"""Below this many pending Mail Items, a run is a deliberate no-op -- not
worth paying SUMMARIZATION's fixed per-invocation cost for a handful of
items. A tuning parameter, not derived from anything; see
docs/requirements.md Open Questions. Bypassed when --limit is given
explicitly, since that's a human asking for a small run on purpose."""

MAX_BATCH_SIZE = 50
"""Above this many pending Mail Items, a run processes only the oldest
MAX_BATCH_SIZE of them and leaves the rest for the next run to pick back
up -- untested at what point SUMMARIZATION's cost or quality stops
scaling flatly with batch size, so this is a deliberately conservative
ceiling, not a protocol-declared limit the way Email/get's is.

This is a per-run item count, independent of ITEMS_PER_REQUEST below:
how much pending work one run attempts, vs. how that work is split into
SUMMARIZATION invocations, are separate questions. How many requests one
run makes falls out of the two (ceil(batch size / ITEMS_PER_REQUEST)),
rather than being its own dial."""

ITEMS_PER_REQUEST = 1
"""How many Mail Items go into one SUMMARIZATION invocation (one Gemini
request). Measured directly: a request's fixed overhead (system prompt
+ schema, re-sent every call instead of amortized across a batch) costs
~190 extra prompt tokens per item at ITEMS_PER_REQUEST=1 versus batching
many items into one request -- on gemini-3.5-flash-lite's $0.30/1M input
rate, under a thousandth of a cent per email. Fixed at 1 for the
isolation this buys (a single Mail Item's content can only affect that
one request, never a neighbor's), since the cost of giving that up is
negligible on current pricing and prompt size -- revisit if either
grows materially (a pricier/more capable model, a much larger system
prompt)."""


@dataclass(frozen=True)
class ProcessResult:
    processed: int


def _format_timestamp_with_age(received_at: str) -> str:
    dt = datetime.fromisoformat(received_at)
    age_minutes = int((datetime.now(timezone.utc) - dt).total_seconds() // 60)
    days, remainder = divmod(age_minutes, 24 * 60)
    hours, minutes = divmod(remainder, 60)
    when = dt.strftime("%Y-%m-%d %H:%M")
    return f"{when} ({days}d {hours}h {minutes}m ago)"


def _pending_items(
    mailbox_dir: Path | None, summaries_dir: Path | None
) -> list[EmailRecord]:
    """Mail Items in the Local Mailbox with no Item Summary yet, oldest first.

    Computed via a set difference over each store's own id listing (one
    directory read each), not by touching the filesystem once per item --
    the earlier version called has_item_summary() per candidate and
    parsed every Mail Item's content just to sort it, even ones already
    done. has_item_summary() is still right for a single lookup; this is
    the bulk "what's done" question, a different job.

    Directory listing order isn't chronological, so oldest-first sorting
    is explicit here -- a fairness/consistency property PROCESSING wants
    regardless of batching (see docs/requirements.md), not just an
    overflow-handling detail.
    """
    pending_ids = list_mail_item_ids(mailbox_dir) - list_item_summary_ids(summaries_dir)
    items = [read_mail_item(item_id, mailbox_dir) for item_id in pending_ids]
    return sorted(items, key=lambda i: i.received_at)


def run(
    summarizer: SummarizerProtocol,
    mailbox_dir: Path | None = None,
    summaries_dir: Path | None = None,
    write: bool = True,
    limit: int | None = None,
    min_batch_size: int = MIN_BATCH_SIZE,
    max_batch_size: int = MAX_BATCH_SIZE,
    items_per_request: int = ITEMS_PER_REQUEST,
) -> ProcessResult:
    """One PROCESSING run.

    Raises on the first failure and does not catch it -- per the
    halt-rather-than-retry REQ. Nothing needs unwinding: each Item
    Summary is written independently, so whatever was already persisted
    before the failure stays done -- including earlier requests within
    this same run, when items_per_request splits the batch into several
    -- and the next run's memoization scan picks up the remainder with
    no special recovery step. Atomicity is therefore scoped to one
    request (items_per_request Mail Items succeed or fail together),
    not to the whole run.

    Below min_batch_size pending Mail Items, a run is a no-op, unless
    limit is given explicitly -- a human asking for a small run on
    purpose bypasses the cost-driven floor. Above max_batch_size, only
    the oldest max_batch_size pending items are processed; the rest are
    simply not included, unwritten, and therefore still pending for the
    next run.

    write=False invokes SUMMARIZATION and prints results as usual but
    skips persisting Item Summaries -- a dry run.
    """
    mailbox_dir = mailbox_dir or local_mailbox_dir()
    pending = _pending_items(mailbox_dir, summaries_dir)
    if limit is None and len(pending) < min_batch_size:
        return ProcessResult(processed=0)

    batch_size = max_batch_size if limit is None else min(max_batch_size, limit)
    batch = pending[:batch_size]
    if not batch:
        return ProcessResult(processed=0)

    processed = 0
    for start in range(0, len(batch), items_per_request):
        request_items = batch[start : start + items_per_request]
        summaries = summarizer.summarize(request_items)
        request_ids = {item.id for item in request_items}
        result_ids = {s.id for s in summaries}
        if result_ids != request_ids:
            raise ValueError(
                f"SUMMARIZATION returned ids {result_ids} but request was {request_ids}"
            )

        for summary in summaries:
            if write:
                write_item_summary(summary, directory=summaries_dir)
            processed += 1
            print(f"  [{processed}/{len(batch)}] {summary.id}: {summary.summary}")

    still_pending = pending[len(batch):]
    if still_pending:
        oldest = _format_timestamp_with_age(still_pending[0].received_at)
        print(f"{processed}/{len(batch)} items processed, {len(still_pending)} remain (oldest: {oldest})")
    else:
        print(f"{processed}/{len(batch)} items processed, 0 remain")
    return ProcessResult(processed=processed)


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="imail-process-batch",
        description="PROCESSING: turn whitelisted Mail Items into Item Summaries.",
    )
    parser.add_argument(
        "--no-write",
        action="store_true",
        help="Invoke SUMMARIZATION and print results without persisting Item Summaries.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        metavar="N",
        help=(
            "Process at most N pending Mail Items this run, bypassing the "
            f"usual minimum-batch-size threshold ({MIN_BATCH_SIZE}). Default: "
            f"nothing below {MIN_BATCH_SIZE} pending, otherwise up to "
            f"{MAX_BATCH_SIZE}."
        ),
    )
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be a positive integer")

    level = os.environ.get("IMAIL_LOG_LEVEL", "INFO")
    log_path = process_log_path()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    file_handler = logging.handlers.TimedRotatingFileHandler(
        log_path, when="D", backupCount=7
    )
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.basicConfig(level=level, handlers=[file_handler])
    try:
        summarizer = GeminiSummarizer()
        result = run(summarizer, write=not args.no_write, limit=args.limit)
    except Exception:
        logger.exception("PROCESSING failed")
        print(f"PROCESSING failed -- see {log_path} for details", file=sys.stderr)
        return 1
    if args.no_write:
        logger.info(
            "PROCESSING complete (--no-write, nothing persisted): %d Mail Items found",
            result.processed,
        )
    else:
        logger.info("PROCESSING complete: processed %d Mail Items", result.processed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
