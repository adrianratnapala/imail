"""SUMMARIZATION: turns a batch of Mail Items into Item Summaries.

See docs/requirements.md, "Formal Pipeline and Definitions" and
"Security and Privacy of SUMMARIZATION" for what this stage is required
to do, including the verified headless Agent Harness invocation shape
(e.g., `pi prompt ... --no-tools --json-schema ...`). That real invocation
isn't implemented here yet -- only DummySummarizer is, deliberately, so
PROCESSING's own mechanistic scaffolding (item_summary.py, process.py) can
be built and exercised end-to-end, including against the real Local Mailbox,
before any real SUMMARIZATION cost is incurred.
"""
from __future__ import annotations

import json
import subprocess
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


class PiSummarizer:
    """A working mechanistic summarizer that shells out to Pi.

    Maintains the flexibility of taking a variable batch size, lumping the
    items into a single prompt call to the Agent Harness.
    """

    def summarize(self, items: list[EmailRecord]) -> list[ItemSummary]:
        if not items:
            return []

        # Build a minimal representation for the prompt. We include
        # subject, snippet, and body (if available) to give the LLM context.
        payload = []
        for item in items:
            payload.append(
                {
                    "id": item.id,
                    "subject": item.raw.get("subject", ""),
                    "snippet": item.raw.get("snippet", ""),
                }
            )

        prompt = (
            "Summarize the following email items. For each item, provide a brief prose "
            "summary and an open-vocabulary list of labels.\n\n"
            + json.dumps(payload, indent=2)
        )

        schema = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "summary": {"type": "string"},
                    "labels": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["id", "summary", "labels"],
                "additionalProperties": False,
            },
        }

        cmd = [
            "pi",
            "-p",
            "-nt",
            "--system-prompt",
            f"You are a strict data processor. Always reply with raw, valid JSON matching this schema, with no markdown formatting or backticks:\n{json.dumps(schema)}",
            prompt,
        ]

        # Use subprocess to invoke Pi headlessly
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)

        raw_output = result.stdout.strip()
        # Clean up any potential markdown backticks that models might still output
        if raw_output.startswith("```json"):
            raw_output = raw_output[7:]
        if raw_output.startswith("```"):
            raw_output = raw_output[3:]
        if raw_output.endswith("```"):
            raw_output = raw_output[:-3]
        raw_output = raw_output.strip()

        try:
            data = json.loads(raw_output)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"Failed to parse Pi output: {result.stdout}") from e

        summaries = []
        for d in data:
            summaries.append(
                ItemSummary(
                    id=d["id"],
                    summary=d["summary"],
                    labels=d["labels"],
                )
            )

        return summaries
