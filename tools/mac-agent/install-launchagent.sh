#!/usr/bin/env bash
#
# Install the chimera-mac-agent as a per-user macOS LaunchAgent.
#
# Why this exists
# ===============
#
# When the agent is spawned via subprocess.Popen (the
# MacAgentClient.autostart path), macOS TCC attributes the
# Accessibility request to the *responsible parent process* — usually
# whichever terminal or IDE launched the Python harness (Terminal,
# iTerm, VS Code's integrated terminal, Cursor's integrated terminal,
# ...). The grant doesn't transfer between parents, so the user gets
# re-prompted "every time" they switch launching contexts.
#
# Running the agent under launchd makes it its own responsible
# process. The TCC grant on the installed .app's bundle ID
# (`com.bogalassr.chimera.macagent`) then persists across sessions,
# terminals, IDEs, and reboots. The Python client connects to the
# already-running agent over gRPC (see MacAgentClient.connect_launchd)
# instead of spawning a new one.
#
# What this script does
# =====================
#
#   1. Build the agent if `--build` is passed (or if no .app exists).
#   2. Copy the signed .app to a stable install location:
#        ~/Library/Application Support/Chimera/ChimeraMacAgent.app
#   3. Generate a per-user bearer token (mode 0600) at
#        ~/Library/Application Support/Chimera/mac-agent/token
#      Existing tokens are reused unless --rotate-token is passed.
#   4. Render the LaunchAgent plist into
#        ~/Library/LaunchAgents/com.bogalassr.chimera.macagent.plist
#   5. `launchctl bootstrap gui/<uid> ...` to load it (and replace any
#      existing instance with `bootout` first).
#   6. Print the one-time instruction to grant Accessibility.
#
# Flags
# =====
#   --build           Run tools/mac-agent/build.sh before installing.
#   --rotate-token    Generate a fresh token even if one already exists.
#   --port <N>        Override the gRPC port (default: 50555).
#   --uninstall       Tear down: bootout, remove plist + state dir.
#   --status          Print launchctl status + handshake info, then exit.
#   --help / -h       Show this help.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
AGENT_DIR="${REPO_ROOT}/agent/chimera-mac-agent"
TEMPLATE="${REPO_ROOT}/tools/mac-agent/launchd/com.bogalassr.chimera.macagent.plist.template"

LABEL="com.bogalassr.chimera.macagent"
PLIST_DST="${HOME}/Library/LaunchAgents/${LABEL}.plist"

INSTALL_ROOT="${HOME}/Library/Application Support/Chimera"
INSTALLED_APP="${INSTALL_ROOT}/ChimeraMacAgent.app"
STATE_DIR="${INSTALL_ROOT}/mac-agent"
TOKEN_FILE="${STATE_DIR}/token"
HANDSHAKE_FILE="${STATE_DIR}/handshake.json"

LOG_DIR="${HOME}/Library/Logs/Chimera"
OUT_LOG="${LOG_DIR}/mac-agent.out"
ERR_LOG="${LOG_DIR}/mac-agent.err"

DEFAULT_PORT="${CHIMERA_MAC_AGENT_PORT:-50555}"
PORT="${DEFAULT_PORT}"
DO_BUILD=0
ROTATE_TOKEN=0
MODE="install"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --build)         DO_BUILD=1 ;;
    --rotate-token)  ROTATE_TOKEN=1 ;;
    --port)          shift; PORT="$1" ;;
    --uninstall)     MODE="uninstall" ;;
    --status)        MODE="status" ;;
    --help|-h)
      sed -n '2,/^set -euo/p' "$0" | sed 's/^# \{0,1\}//' | head -n -1
      exit 0
      ;;
    *)
      echo "unknown flag: $1" >&2
      exit 2
      ;;
  esac
  shift
done

uid="$(id -u)"
domain="gui/${uid}"
service_target="${domain}/${LABEL}"

bootout_if_loaded() {
  if launchctl print "${service_target}" >/dev/null 2>&1; then
    echo ">> launchctl bootout ${service_target}"
    launchctl bootout "${service_target}" 2>/dev/null || true
    # `bootout` is async; wait for it to actually disappear so a
    # subsequent bootstrap doesn't race against the old instance.
    for _ in 1 2 3 4 5 6 7 8 9 10; do
      launchctl print "${service_target}" >/dev/null 2>&1 || break
      sleep 0.2
    done
  fi
}

case "${MODE}" in

  status)
    if launchctl print "${service_target}" >/dev/null 2>&1; then
      echo ">> launchctl print ${service_target}"
      launchctl print "${service_target}" | sed -n '1,/last exit code/p'
    else
      echo "not loaded: ${service_target}"
    fi
    if [[ -f "${HANDSHAKE_FILE}" ]]; then
      echo ""
      echo ">> handshake.json:"
      cat "${HANDSHAKE_FILE}"
    else
      echo "no handshake file at ${HANDSHAKE_FILE}"
    fi
    exit 0
    ;;

  uninstall)
    bootout_if_loaded
    if [[ -f "${PLIST_DST}" ]]; then
      rm -f "${PLIST_DST}"
      echo ">> removed ${PLIST_DST}"
    fi
    # State (token, handshake) and the installed .app are kept on
    # purpose — the user may want to reinstall and keep the existing
    # TCC grant tied to the .app's cdhash. Print the paths so they
    # can clean up manually if they want.
    echo ""
    echo "kept (delete manually if you want a clean slate):"
    echo "  ${INSTALLED_APP}"
    echo "  ${STATE_DIR}"
    echo "  ${LOG_DIR}/mac-agent.{out,err}"
    exit 0
    ;;

  install)
    : # fall through to install logic below
    ;;
esac

# ---------------------------------------------------------------------
# install
# ---------------------------------------------------------------------

if [[ ! -f "${TEMPLATE}" ]]; then
  echo "ERROR: plist template not found at ${TEMPLATE}" >&2
  exit 1
fi

if [[ ${DO_BUILD} -eq 1 ]]; then
  echo ">> running build.sh"
  bash "${REPO_ROOT}/tools/mac-agent/build.sh"
fi

# Locate a freshly built .app under .build/.
candidate_apps=(
  "${AGENT_DIR}/.build/release/ChimeraMacAgent.app"
  "${AGENT_DIR}/.build/arm64-apple-macosx/release/ChimeraMacAgent.app"
  "${AGENT_DIR}/.build/x86_64-apple-macosx/release/ChimeraMacAgent.app"
  "${AGENT_DIR}/.build/debug/ChimeraMacAgent.app"
  "${AGENT_DIR}/.build/arm64-apple-macosx/debug/ChimeraMacAgent.app"
  "${AGENT_DIR}/.build/x86_64-apple-macosx/debug/ChimeraMacAgent.app"
)
SRC_APP=""
for c in "${candidate_apps[@]}"; do
  if [[ -d "$c" ]]; then SRC_APP="$c"; break; fi
done
if [[ -z "${SRC_APP}" ]]; then
  echo "ERROR: no ChimeraMacAgent.app under ${AGENT_DIR}/.build/" >&2
  echo "       run: bash tools/mac-agent/build.sh   (or pass --build)" >&2
  exit 1
fi

# Resolve symlinks so the eventual codesign anchor matches what TCC
# sees. SPM places .build/release as a symlink to .build/<arch>/release.
SRC_APP="$(/usr/bin/python3 -c 'import sys, os; print(os.path.realpath(sys.argv[1]))' "${SRC_APP}")"

mkdir -p "${INSTALL_ROOT}" "${STATE_DIR}" "${LOG_DIR}"

# Stop any running instance before we overwrite the bundle. Replacing
# a Mach-O while it's running is generally safe on macOS but the
# launchd respawn would race against our copy.
bootout_if_loaded

echo ">> installing ${SRC_APP}"
echo "   -> ${INSTALLED_APP}"
# `ditto` preserves resource forks, xattrs, ACLs, and (critically) the
# embedded code signature. `cp -R` mostly does the same on modern macOS
# but ditto is the documented "this won't break codesign" tool.
rm -rf "${INSTALLED_APP}"
ditto "${SRC_APP}" "${INSTALLED_APP}"

# Re-sign in place. Copying preserves the cdhash, but we want to be
# defensive: if the copy ever introduces even a one-byte xattr drift,
# the cdhash flips and TCC treats the install as a brand-new app.
# Re-running codesign right here makes the cdhash deterministic
# against the installed bytes, not against whatever was in .build/.
if [[ -n "${CHIMERA_SIGN_IDENTITY:-}" ]]; then
  echo ">> codesign with Developer ID: ${CHIMERA_SIGN_IDENTITY}"
  codesign --force --options runtime --sign "${CHIMERA_SIGN_IDENTITY}" "${INSTALLED_APP}"
else
  echo ">> codesign ad-hoc (-s -)  (set CHIMERA_SIGN_IDENTITY for a stable identity)"
  codesign --force --sign - "${INSTALLED_APP}"
fi
codesign --verify --verbose "${INSTALLED_APP}" 2>&1 | sed 's/^/   /'

INSTALLED_BIN="${INSTALLED_APP}/Contents/MacOS/chimera-mac-agent"
if [[ ! -x "${INSTALLED_BIN}" ]]; then
  echo "ERROR: installed binary missing or not executable: ${INSTALLED_BIN}" >&2
  exit 1
fi

# Token: reuse existing unless caller asked to rotate. Mode 0600 so
# only the user can read it.
if [[ ${ROTATE_TOKEN} -eq 1 || ! -s "${TOKEN_FILE}" ]]; then
  echo ">> generating token at ${TOKEN_FILE}"
  umask 077
  /usr/bin/python3 -c 'import secrets,sys; sys.stdout.write(secrets.token_urlsafe(32))' \
      > "${TOKEN_FILE}"
  chmod 600 "${TOKEN_FILE}"
fi
TOKEN_VAL="$(cat "${TOKEN_FILE}")"

# Old handshake from a previous install is meaningless — the new
# instance will write a fresh one once it binds.
rm -f "${HANDSHAKE_FILE}"

echo ">> rendering plist -> ${PLIST_DST}"
mkdir -p "$(dirname "${PLIST_DST}")"
# Substitute placeholders. Using python for substitution because sed's
# delimiter handling fights file paths with `/` and `&`.
TEMPLATE_PATH="${TEMPLATE}" \
INSTALLED_BIN="${INSTALLED_BIN}" \
TOKEN_VAL="${TOKEN_VAL}" \
PORT="${PORT}" \
HANDSHAKE_FILE="${HANDSHAKE_FILE}" \
OUT_LOG="${OUT_LOG}" \
ERR_LOG="${ERR_LOG}" \
PLIST_DST="${PLIST_DST}" \
/usr/bin/python3 - <<'PY'
import os
from pathlib import Path
src = Path(os.environ["TEMPLATE_PATH"]).read_text()
out = (
    src
    .replace("__BIN__", os.environ["INSTALLED_BIN"])
    .replace("__TOKEN__", os.environ["TOKEN_VAL"])
    .replace("__PORT__", os.environ["PORT"])
    .replace("__HANDSHAKE_FILE__", os.environ["HANDSHAKE_FILE"])
    .replace("__OUT_LOG__", os.environ["OUT_LOG"])
    .replace("__ERR_LOG__", os.environ["ERR_LOG"])
)
Path(os.environ["PLIST_DST"]).write_text(out)
PY

# The plist holds the bearer token in plaintext. ~/Library/LaunchAgents
# is mode 0700 by default but tighten the file itself to 0600 so a
# misconfigured umask can't widen it.
chmod 600 "${PLIST_DST}"

# Validate the plist parses before handing it to launchd; a malformed
# plist gets silently rejected with no useful error.
if ! plutil -lint "${PLIST_DST}" >/dev/null; then
  echo "ERROR: plutil rejected ${PLIST_DST}" >&2
  plutil -lint "${PLIST_DST}" >&2
  exit 1
fi

echo ">> launchctl bootstrap ${domain} ${PLIST_DST}"
launchctl bootstrap "${domain}" "${PLIST_DST}"
launchctl enable "${service_target}"
launchctl kickstart "${service_target}" >/dev/null 2>&1 || true

# Wait for the handshake file so we can confirm the agent is actually
# listening. Up to ~10s; the first launch can be slower while ATS /
# code-signing checks warm up.
echo -n ">> waiting for handshake "
for _ in $(seq 1 50); do
  if [[ -s "${HANDSHAKE_FILE}" ]]; then
    echo " ok"
    break
  fi
  echo -n "."
  sleep 0.2
done
if [[ ! -s "${HANDSHAKE_FILE}" ]]; then
  echo ""
  echo "WARN: agent did not write a handshake within 10s." >&2
  echo "      check logs: ${ERR_LOG}" >&2
fi

cat <<EOF

installed: ${LABEL}
  app:        ${INSTALLED_APP}
  plist:      ${PLIST_DST}
  token:      ${TOKEN_FILE}
  handshake:  ${HANDSHAKE_FILE}
  logs:       ${OUT_LOG}
              ${ERR_LOG}

ONE-TIME ACCESSIBILITY GRANT
============================
  System Settings -> Privacy & Security -> Accessibility -> "+"
  Drag in: ${INSTALLED_APP}
  Toggle it on.

After that, the grant is anchored to the .app's bundle ID
(${LABEL}) and survives reboots, terminal switches, and Python
harness reruns. No more re-prompting.

To stop / remove:   bash tools/mac-agent/install-launchagent.sh --uninstall
To check status:    bash tools/mac-agent/install-launchagent.sh --status
EOF
