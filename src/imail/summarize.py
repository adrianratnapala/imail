"""SUMMARIZATION: turns a batch of Mail Items into Item Summaries.

See docs/requirements.md, "Formal Pipeline and Definitions" and
"Security and Privacy of SUMMARIZATION" for what this stage is required
to do, including the verified headless-Claude-Code invocation shape
(`claude -p --allowedTools "" --permission-mode dontAsk --output-format
json --json-schema ...`). That real invocation isn't implemented here yet
-- only DummySummarizer is, deliberately, so PROCESSING's own mechanistic
scaffolding (item_summary.py, process.py) can be built and exercised
end-to-end, including against the real Local Mailbox, before any real
SUMMARIZATION cost is incurred.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from imail.jmap import EmailRecord


@dataclass(frozen=True)
class ItemSummary:
    """The per-Mail-Item output of SUMMARIZATION: prose plus Labels."""

    id: str
    summary: str
    labels: list[str]


class SummarizerProtocol(Protocol):
    """What process.run() needs from a summarizer -- lets tests (and, for
    now, real CLI runs) substitute DummySummarizer for the real thing."""

    def summarize(self, items: list[EmailRecord]) -> list[ItemSummary]: ...


class DummySummarizer:
    """A placeholder SummarizerProtocol -- no real invocation, no cost.

    Every returned summary/label is obviously fake, so dummy output can
    safely land in the real Item Summary store without ever being
    mistaken for a real one later -- it's meant to be thrown away once
    the real, headless-Claude-Code-backed Summarizer replaces this.
    """

    def __init__(self, fail_on: str | None = None, drop_id: str | None = None):
        self._fail_on = fail_on
        self._drop_id = drop_id

    def summarize(self, items: list[EmailRecord]) -> list[ItemSummary]:
        results = []
        for item in items:
            if item.id == self._fail_on:
                raise RuntimeError("simulated SUMMARIZATION failure")
            if item.id == self._drop_id:
                continue
            results.append(
                ItemSummary(
                    id=item.id,
                    summary=f"(dummy summary -- no real SUMMARIZATION yet) {item.id}",
                    labels=["dummy"],
                )
            )
        return results
