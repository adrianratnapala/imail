# Pi Migration Plan

This document outlines the phased migration of `imail`'s Agent architecture from its initial Claude Code design to the `pi` Agent Harness, optimizing for explicit prompt templating and KV-cache reuse (e.g., Google Gemini).

## Phase 1: The Pure Port (Documentation & Harness Only)
*Status: Complete*

Adapt the project's meta-files and specifications so that `pi` is the recognized harness, preserving the exact "scaffolding-only" state the project is currently in. No Python logic is touched.

1. **Rename Context File:** Rename `CLAUDE.md` to `AGENTS.md` so `pi` natively discovers project rules.
2. **Update Specifications:** Update `docs/requirements.md` to generalize references from Claude Code to a generic Agent Harness (like `pi`). Update REQ 15 to reflect `--no-tools` rather than Claude-specific flags.
3. **Update Docstrings:** Update `src/imail/summarize.py` docstrings to reference the headless `pi` invocation shape while keeping `DummySummarizer` intact.

## Phase 2: Implementing the Baseline Real Summarization
*Status: Pending*

Implement the initial LLM pipeline exactly as originally planned (via subprocess), but using Pi.

1. **The Shell-Out:** Replace (or add alongside) `DummySummarizer` with `PiSummarizer`.
2. **Subprocess Call:** Use `subprocess.run` to call `pi prompt "<batch_string>" --no-tools --json "<schema>"`.
3. **Parsing:** Parse the JSON output into `ItemSummary` objects and persist them.

## Phase 3: KV-Cache & Template Optimization (The "Pi" Way)
*Status: Pending*

Refactor the working baseline to leverage Pi's specific strengths, ensuring strict prompt structure to maximize provider KV-caching.

1. **Extract Templates:** Move the summarization prompt into a Pi prompt template (`docs/prompt-templates/summarize.md`).
2. **Extract Schema:** Move the JSON schema into a file (`src/imail/summary_schema.json`).
3. **Update Call:** Modify `PiSummarizer` to call `pi prompt "@summarize" --arg items="..."` to enforce static prefixes.

## Phase 4: Mechanistic Fan-Out and MCP Integration (Future)
*Status: Pending*

* **Python as MCP Server:** Retain Python as the strict, deterministic orchestrator for `PROCESSING`. Wrap it in an MCP server (using the Python MCP SDK) so a top-level Agent (like a Digest Agent) can safely query the inbox via an exposed `sync_and_summarize_inbox()` tool.
* **Subagent Fan-Out:** Inside that tool, the Python mechanistic code handles memoization and fans out sub-calls (via the subprocess `pi` shell-out) to analyze emails individually or in cache-optimized batches.
* This achieves the "Orchestrator-Worker" pattern while strictly enforcing the project's security and idempotency guarantees (REQ 7, REQ 15), avoiding the risk of inverting control to an LLM over unstructured inbox data.
