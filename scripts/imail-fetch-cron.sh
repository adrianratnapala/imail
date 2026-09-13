#!/usr/bin/env bash
# Runs FETCHING under a non-blocking lock, so an overrunning invocation
# never overlaps the next scheduled one -- it just gets skipped instead.
# See docs/requirements.md, "Scheduling".
set -euo pipefail
cd "$(dirname "$0")/.."

# cron's environment never sources ~/.bashrc, so without these uv falls
# back to its own default of a project-local .venv instead of the
# container's shared venv at /opt/venvs/project -- diverging from every
# interactive shell, which does get these via /opt/dotfiles/bashrc.
export UV_PROJECT_ENVIRONMENT=/opt/venvs/project
export UV_LINK_MODE=copy

exec flock -n /tmp/imail-fetch.lock /usr/local/bin/uv run imail-fetch
