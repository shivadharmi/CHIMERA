#!/usr/bin/env bash
# chimera-proxy runner — wraps `mitmdump` with the chimera addon.
#
# Usage:
#   ./run.sh <events_path> [--port 8080] [extra mitmdump args...]
#
# Example:
#   ./run.sh /tmp/chimera-events.jsonl --port 18080
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "usage: $0 <events_path> [mitmdump args...]" >&2
  exit 2
fi

EVENTS_PATH="$1"; shift
ADDON_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

exec mitmdump \
  -q \
  -s "${ADDON_DIR}/addon.py" \
  --set "events_path=${EVENTS_PATH}" \
  "$@"
