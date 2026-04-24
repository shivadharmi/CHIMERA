"""IPC layer for CHIMERA (Phase 3).

Houses gRPC clients that talk to the Swift `chimera-mac-agent` and the
TypeScript `chimera-browser-ext` extension. Generated protobuf + gRPC
stubs live under ``_generated/`` and are committed so plain installs
work without a protoc toolchain. Regenerate via ``tools/proto/regen.sh``.
"""
