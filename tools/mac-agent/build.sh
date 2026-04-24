#!/usr/bin/env bash
# Build + codesign the CHIMERA mac-agent (Phase 3 work item 2).
#
# Produces a release binary at:
#   agent/chimera-mac-agent/.build/release/chimera-mac-agent
#
# Signing modes:
#   default        ad-hoc sign (`codesign -s -`) — fine for local lab runs.
#                  TCC prompts still fire the first time and persist per
#                  binary hash; rebuilding invalidates persisted grants.
#
#   CHIMERA_SIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)"
#                  signs with the supplied Developer-ID identity. Required
#                  if you want TCC grants to survive across rebuilds.
#
# Extra env:
#   CHIMERA_BUILD_SHA         stamped into the Health response's build_sha.
#                             Defaults to `git rev-parse --short HEAD` or "dev".
#   CHIMERA_MAC_AGENT_CONFIG  forwards to `swift build -c <value>`, default "release".

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
AGENT_DIR="${REPO_ROOT}/agent/chimera-mac-agent"
CONFIG="${CHIMERA_MAC_AGENT_CONFIG:-release}"

# Resolve a build SHA for provenance in Health responses.
if [[ -z "${CHIMERA_BUILD_SHA:-}" ]]; then
  if command -v git >/dev/null 2>&1 && git -C "${REPO_ROOT}" rev-parse --short HEAD >/dev/null 2>&1; then
    CHIMERA_BUILD_SHA="$(git -C "${REPO_ROOT}" rev-parse --short HEAD)"
  else
    CHIMERA_BUILD_SHA="dev"
  fi
fi
export CHIMERA_BUILD_SHA

echo ">> swift build -c ${CONFIG}  (SHA=${CHIMERA_BUILD_SHA})"
cd "${AGENT_DIR}"
swift build -c "${CONFIG}"

BIN="${AGENT_DIR}/.build/${CONFIG}/chimera-mac-agent"
if [[ ! -x "${BIN}" ]]; then
  # Swift may place architecture-specific builds under e.g. arm64-apple-macosx.
  BIN="$(find "${AGENT_DIR}/.build" -type f -name chimera-mac-agent -perm -u+x | head -n 1 || true)"
fi
if [[ ! -x "${BIN}" ]]; then
  echo "ERROR: could not locate built binary under .build/" >&2
  exit 1
fi

if [[ -n "${CHIMERA_SIGN_IDENTITY:-}" ]]; then
  echo ">> codesign with Developer ID: ${CHIMERA_SIGN_IDENTITY}"
  codesign --force --options runtime --sign "${CHIMERA_SIGN_IDENTITY}" "${BIN}"
else
  echo ">> codesign ad-hoc (-s -)"
  codesign --force --sign - "${BIN}"
fi

codesign --verify --verbose "${BIN}" 2>&1 | sed 's/^/   /'

echo ">> built: ${BIN}"
