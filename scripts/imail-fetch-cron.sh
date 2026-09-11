#!/usr/bin/env bash
# Runs FETCHING under a non-blocking lock, so an overrunning invocation
# never overlaps the next scheduled one -- it just gets skipped instead.
# See docs/requirements.md, "Scheduling".
set -euo pipefail
cd "$(dirname "$0")/.."
exec flock -n /tmp/imail-fetch.lock /usr/local/bin/uv run imail-fetch
