#!/usr/bin/env bash
# Regenerate CHIMERA gRPC stubs from proto/ into:
#   - chimera/ipc/_generated/              (Python stubs, committed)
#   - agent/chimera-mac-agent/Sources/ChimeraMacAgent/Generated/
#                                          (Swift stubs, committed)
#
# Plain installs do not need to run this script — the generated code
# is committed. It's here so anyone editing the .proto files can
# regenerate cleanly.
#
# Python requirements:
#   uv pip install --group phase3   (or `pip install -e ".[phase3]"`)
# Swift requirements:
#   protoc and the two grpc-swift plugins on PATH. On macOS:
#     brew install protobuf
#     brew install grpc-swift           # installs protoc-gen-grpc-swift
#     brew install swift-protobuf       # installs protoc-gen-swift
#   If Swift plugins are absent this script prints a warning and skips
#   Swift codegen; Python stubs still regenerate.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PROTO_DIR="${REPO_ROOT}/proto"
PY_OUT="${REPO_ROOT}/chimera/ipc/_generated"
SWIFT_OUT="${REPO_ROOT}/agent/chimera-mac-agent/Sources/ChimeraMacAgent/Generated"

mkdir -p "${PY_OUT}" "${SWIFT_OUT}"

# Pick the Python interpreter: prefer an activated venv, else python3.
if [[ -n "${VIRTUAL_ENV:-}" && -x "${VIRTUAL_ENV}/bin/python" ]]; then
  PYTHON="${VIRTUAL_ENV}/bin/python"
elif [[ -x "${REPO_ROOT}/.venv/bin/python" ]]; then
  PYTHON="${REPO_ROOT}/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON="python3"
else
  PYTHON="python"
fi

PROTO_FILES=(
  "common.proto"
  "mac_agent.proto"
  "browser_ext.proto"
)

echo ">> Regenerating Python stubs into ${PY_OUT#"${REPO_ROOT}/"}"
"${PYTHON}" -m grpc_tools.protoc \
  -I "${PROTO_DIR}" \
  --python_out="${PY_OUT}" \
  --pyi_out="${PY_OUT}" \
  --grpc_python_out="${PY_OUT}" \
  "${PROTO_FILES[@]/#/${PROTO_DIR}/}"

# grpc_tools.protoc emits imports of the form `import common_pb2 as ...`,
# which only resolves if the output directory is on sys.path. Rewrite
# those into relative imports so `from chimera.ipc._generated import …`
# works without a sys.path hack.
"${PYTHON}" "${REPO_ROOT}/tools/proto/_rewrite_imports.py" "${PY_OUT}"

# Drop in the marker + __init__.py so the generated directory is a
# proper Python package (the rewrite script creates __init__.py only
# if absent, so re-runs are idempotent).

# Homebrew renamed the `grpc-swift` formula to `protoc-gen-grpc-swift`
# and the binary is now `protoc-gen-grpc-swift-2` (grpc-swift v2). The
# legacy v1 binary is `protoc-gen-grpc-swift`. Detect whichever exists
# and match the `--grpc-swift*_out=` flag to it — protoc derives the
# flag prefix from the plugin binary's `protoc-gen-<NAME>` segment.
GRPC_SWIFT_PLUGIN=""
GRPC_SWIFT_FLAG=""
if command -v protoc-gen-grpc-swift-2 >/dev/null 2>&1; then
  GRPC_SWIFT_PLUGIN="protoc-gen-grpc-swift-2"
  GRPC_SWIFT_FLAG="grpc-swift-2"
elif command -v protoc-gen-grpc-swift >/dev/null 2>&1; then
  GRPC_SWIFT_PLUGIN="protoc-gen-grpc-swift"
  GRPC_SWIFT_FLAG="grpc-swift"
fi

# The mac-agent Swift binary only consumes common.proto + mac_agent.proto.
# browser_ext.proto is for the TypeScript extension — its TS codegen
# lives elsewhere (work item 10) and its Swift stubs would be dead
# code in the mac-agent package.
SWIFT_PROTO_FILES=(
  "common.proto"
  "mac_agent.proto"
)

if command -v protoc >/dev/null 2>&1 \
   && command -v protoc-gen-swift >/dev/null 2>&1 \
   && [[ -n "${GRPC_SWIFT_PLUGIN}" ]]; then
  echo ">> Regenerating Swift stubs into ${SWIFT_OUT#"${REPO_ROOT}/"}"
  echo "   using ${GRPC_SWIFT_PLUGIN} (--${GRPC_SWIFT_FLAG}_out=...)"
  # Clean old Swift output so removed protos (or a shrunk file set)
  # don't leave stale stubs behind.
  rm -f "${SWIFT_OUT}"/*.swift
  protoc \
    -I "${PROTO_DIR}" \
    --swift_out="${SWIFT_OUT}" \
    --swift_opt=Visibility=Public \
    "--${GRPC_SWIFT_FLAG}_out=${SWIFT_OUT}" \
    "--${GRPC_SWIFT_FLAG}_opt=Visibility=Public,Client=true,Server=true" \
    "${SWIFT_PROTO_FILES[@]/#/${PROTO_DIR}/}"
else
  echo ">> Swift plugins not found on PATH — skipping Swift codegen."
  echo "   brew install protobuf grpc-swift swift-protobuf"
fi

echo ">> Done."
