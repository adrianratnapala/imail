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
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import httpx

from imail.jmap import EmailRecord

SNIPPET_MAX_CHARS = 1000
"""Cap on how much body text goes into a prompt per Mail Item. Real
email bodies run from ~100 chars to 170k+ chars (newsletters); sending
the full body would blow up SUMMARIZATION's cost unpredictably, so this
is a preview, not the whole thing -- a tuning parameter, not derived
from anything."""


def _extract_snippet(raw: dict, max_chars: int = SNIPPET_MAX_CHARS) -> str:
    """Pull a plain-text preview out of a JMAP Email object's body.

    JMAP never puts body text directly on the Email object -- `textBody`
    and `htmlBody` are lists of body-part metadata (partId, type, ...),
    and the actual text lives in `bodyValues`, keyed by partId. Prefers
    the text/plain part; falls back to the HTML part with tags stripped
    if there's no usable text/plain content.
    """
    body_values = raw.get("bodyValues") or {}

    def parts_text(parts: list[dict]) -> str:
        return "".join(
            body_values.get(part["partId"], {}).get("value", "") for part in parts
        )

    text = parts_text(raw.get("textBody") or [])
    if not text.strip():
        html = parts_text(raw.get("htmlBody") or [])
        text = re.sub(r"<[^>]+>", " ", html)

    text = " ".join(text.split())
    if len(text) > max_chars:
        text = text[:max_chars] + "..."
    return text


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


class GeminiSummarizer:
    """A mechanistic summarizer that calls the Gemini API directly via HTTPX.

    summarize() sends everything it's given in exactly one request -- the
    batch size is however many items the caller passes in, nothing more.
    Isolation (one item per call) vs. batching (many items per call) is a
    caller-level choice, made by how many items go into one summarize()
    call; this class doesn't second-guess it. How many HTTP requests
    happen per PROCESSING run is a separate, higher-level decision that
    belongs to process.py, not here.
    """

    def __init__(self, model: str | None = None, http: httpx.Client | None = None):
        # Default to the environment's selected model, or a fast fallback
        self.model = model or os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
        # Ensure we don't accidentally use a provider prefix like "google/"
        if self.model.startswith("google/"):
            self.model = self.model[7:]

        self.api_key = os.environ.get("GEMINI_API_KEY")
        if not self.api_key:
            raise ValueError("GEMINI_API_KEY environment variable is required")

        # Injectable so tests can swap in an httpx.MockTransport, same as
        # JMAPClient -- never touches the real Gemini API in the test suite.
        self._http = http or httpx.Client()

        # Keep a reference to the usage metadata for telemetry
        self.last_usage = {}

    def summarize(self, items: list[EmailRecord]) -> list[ItemSummary]:
        if not items:
            return []

        xml_items = "\n".join(
            f'<email id="{item.id}">\n'
            f'  <subject>{item.raw.get("subject", "").replace("<", "&lt;").replace(">", "&gt;")}</subject>\n'
            f'  <snippet>{_extract_snippet(item.raw).replace("<", "&lt;").replace(">", "&gt;")}</snippet>\n'
            f"</email>"
            for item in items
        )
        prompt = (
            "Summarize the following email items. For each item, provide a brief prose "
            "summary and an open-vocabulary list of labels.\n\n"
            + xml_items
        )

        base_dir = Path(__file__).resolve().parent.parent.parent
        template_path = base_dir / "docs" / "prompt-templates" / "summarize.md"
        schema_path = base_dir / "src" / "imail" / "summary_schema.json"

        with open(template_path, "r") as f:
            template_text = f.read().strip()

        with open(schema_path, "r") as f:
            schema_text = f.read().strip()

        static_system_prompt = f"{template_text}\n\nSCHEMA:\n{schema_text}"

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent?key={self.api_key}"

        payload = {
            "system_instruction": {
                "parts": [{"text": static_system_prompt}]
            },
            "contents": [{
                "parts": [{"text": prompt}]
            }],
            "generationConfig": {
                "responseMimeType": "application/json"
            }
        }

        response = self._http.post(url, json=payload, timeout=60.0)
        response.raise_for_status()
        data = response.json()
        self.last_usage = data.get("usageMetadata", {})

        try:
            raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
            result_json = json.loads(raw_text)
        except (KeyError, IndexError, json.JSONDecodeError) as e:
            raise RuntimeError(f"Failed to parse Gemini output: {data}") from e

        return [
            ItemSummary(id=d["id"], summary=d["summary"], labels=d["labels"])
            for d in result_json
        ]
