#!/bin/sh
# Run the on-site checklist. Prefer the server container so the ADB key matches
# the one the scheduler will use. Fall back to a checkout on a laptop.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
if command -v docker >/dev/null 2>&1 && docker compose -f "$ROOT/docker-compose.yml" ps --status running --services 2>/dev/null | grep -q '^signage$'; then
  exec docker compose -f "$ROOT/docker-compose.yml" exec -T signage python -m app.onsite "$@"
fi
export PYTHONPATH="$ROOT/backend${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m app.onsite "$@"
