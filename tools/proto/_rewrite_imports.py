"""Rewrite grpc_tools.protoc output for use as a nested Python package.

`grpc_tools.protoc` emits imports like:

    import common_pb2 as common__pb2

which only resolve if the output directory itself is on ``sys.path``.
For CHIMERA we commit generated code under ``chimera/ipc/_generated/``
and want callers to ``from chimera.ipc._generated import mac_agent_pb2``.

This script rewrites the generated ``*_pb2.py`` / ``*_pb2_grpc.py`` /
``*_pb2.pyi`` files so their inter-module imports are relative:

    from . import common_pb2 as common__pb2

It also writes an ``__init__.py`` in the target directory if one is
absent, turning the directory into a proper package.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

# Names of .proto files in proto/ (without the extension). Keep in
# sync with tools/proto/regen.sh.
PROTO_MODULES = ("common", "mac_agent", "browser_ext")


def rewrite_file(path: Path, modules: tuple[str, ...]) -> None:
    original = path.read_text()
    updated = original

    for module in modules:
        # "import common_pb2 as common__pb2"  ->  "from . import common_pb2 as common__pb2"
        updated = re.sub(
            rf"^import {re.escape(module)}_pb2 as ",
            f"from . import {module}_pb2 as ",
            updated,
            flags=re.MULTILINE,
        )
        # grpc-python stubs import the _pb2 module by-name:
        # "import mac_agent_pb2 as mac__agent__pb2"  -> relative
        updated = re.sub(
            rf"^import {re.escape(module)}_pb2$",
            f"from . import {module}_pb2",
            updated,
            flags=re.MULTILINE,
        )

    if updated != original:
        path.write_text(updated)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(f"usage: {argv[0]} <output-dir>", file=sys.stderr)
        return 2
    out_dir = Path(argv[1])
    if not out_dir.is_dir():
        print(f"no such directory: {out_dir}", file=sys.stderr)
        return 2

    for py_file in sorted(out_dir.glob("*_pb2*.py*")):
        rewrite_file(py_file, PROTO_MODULES)

    init_py = out_dir / "__init__.py"
    if not init_py.exists():
        init_py.write_text(
            '"""Generated gRPC stubs for CHIMERA.\n\n'
            "Do not edit by hand. Regenerate via tools/proto/regen.sh.\n"
            '"""\n'
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
