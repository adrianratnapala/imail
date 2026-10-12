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
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import httpx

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


class GeminiSummarizer:
    """A working mechanistic summarizer that calls the Gemini API directly via HTTPX.

    Implements Optimization TODOs:
    - Zero Node.js boot latency (direct API call).
    - Zero harness overhead (no AGENTS.md or pi base prompts).
    - XML-style input formatting for token efficiency.
    """

    def __init__(self, model: str | None = None):
        # Default to the environment's selected model, or a fast fallback
        self.model = model or os.environ.get("PI_MODEL", "gemini-1.5-flash")
        # Ensure we don't accidentally use a provider prefix like "google/"
        if self.model.startswith("google/"):
            self.model = self.model[7:]
            
        self.api_key = os.environ.get("GEMINI_API_KEY")
        if not self.api_key:
            raise ValueError("GEMINI_API_KEY environment variable is required")
            
        # Keep a reference to the usage metadata for telemetry
        self.last_usage = {}

    def summarize(self, items: list[EmailRecord]) -> list[ItemSummary]:
        if not items:
            return []
            
        # Reset telemetry for this run
        self.last_usage = {}

        # We enforce 5x1 Isolation structurally inside the Summarizer loop itself.
        # This keeps the top-level processing batch logic exactly the same, 
        # while preventing cross-contamination at the prompt layer.
        all_summaries = []
        for item in items:
            # Optimization TODO #1: XML-style formatting for lower token counts
            subject = item.raw.get("subject", "").replace("<", "&lt;").replace(">", "&gt;")
            snippet = item.raw.get("snippet", "").replace("<", "&lt;").replace(">", "&gt;")
            
            xml_payload = (
                f'<email id="{item.id}">\n'
                f'  <subject>{subject}</subject>\n'
                f'  <snippet>{snippet}</snippet>\n'
                f'</email>'
            )

            prompt = (
                "Summarize the following email items. For each item, provide a brief prose "
                "summary and an open-vocabulary list of labels.\n\n"
                + xml_payload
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

            response = httpx.post(url, json=payload, timeout=60.0)
            response.raise_for_status()
            data = response.json()
            
            # Aggregate usage stats across all the 1x1 calls
            usage = data.get("usageMetadata", {})
            for k in ["promptTokenCount", "candidatesTokenCount", "cachedContentTokenCount", "totalTokenCount"]:
                self.last_usage[k] = self.last_usage.get(k, 0) + usage.get(k, 0)

            try:
                raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
                result_json = json.loads(raw_text)
            except (KeyError, IndexError, json.JSONDecodeError) as e:
                raise RuntimeError(f"Failed to parse Gemini output: {data}") from e

            for d in result_json:
                all_summaries.append(
                    ItemSummary(
                        id=d["id"],
                        summary=d["summary"],
                        labels=d["labels"],
                    )
                )

        return all_summaries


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

        # Load the static prompt template and schema
        base_dir = Path(__file__).resolve().parent.parent.parent
        template_path = base_dir / "docs" / "prompt-templates" / "summarize.md"
        schema_path = base_dir / "src" / "imail" / "summary_schema.json"

        with open(template_path, "r") as f:
            template_text = f.read().strip()
            
        with open(schema_path, "r") as f:
            schema_text = f.read().strip()

        static_system_prompt = f"{template_text}\n\nSCHEMA:\n{schema_text}"

        cmd = [
            "pi",
            "-p",
            "-nt",
            "--system-prompt",
            static_system_prompt,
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
