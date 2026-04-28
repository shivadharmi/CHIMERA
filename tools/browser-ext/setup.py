"""Interactive setup + connectivity test for ``chimera-browser-ext``.

Run this from the repo root with the venv active:

    python tools/browser-ext/setup.py

What it does:
1. Starts a one-shot ``BrowserExtRelay`` on a free localhost port.
2. Prints the JS snippet you need to paste into the extension's
   service-worker DevTools console so the extension knows where to
   connect.
3. Waits for the extension to send its ``hello`` frame.
4. Performs a minimal CDP roundtrip: attach a tab, evaluate
   ``document.title``, print the result. Proves the relay path works
   end-to-end.

The relay shuts down on exit. The extension stays loaded but
disconnects cleanly; load the next relay URL into
``chrome.storage.local`` if you want to reconnect.
"""

from __future__ import annotations

import os
import sys
import time

from chimera.ipc.browser_ext_client import BrowserExtRelay, BrowserExtRelayError


# Page used for the smoke roundtrip — short, stable, no auth.
SMOKE_URL = "https://example.com/"

# The extension defaults to ws://127.0.0.1:7145/relay with a fixed
# localhost-only token (see DEFAULT_RELAY_URL / DEFAULT_RELAY_TOKEN in
# agent/chimera-browser-ext/src/background.ts). Both sides match those
# defaults so no chrome.storage.local paste is needed for a default
# setup. Override via env vars only if you need a non-default port.
_DEFAULT_PORT = 7145
_DEFAULT_TOKEN = "chimera-localhost-dev"
_PINNED_PORT = int(os.environ.get("CHIMERA_BROWSER_EXT_PORT", str(_DEFAULT_PORT)))
_PINNED_TOKEN = os.environ.get("CHIMERA_BROWSER_EXT_TOKEN") or _DEFAULT_TOKEN


def _print_status(relay: BrowserExtRelay) -> None:
    print("\n" + "=" * 72)
    print(f"chimera browser-ext relay listening on {relay.url()}")
    print("Token (matches extension's hardcoded default): " + relay.token)
    print()
    print("If this is your first run:")
    print("  1. Build + load the unpacked extension (one-time):")
    print("       cd agent/chimera-browser-ext && npm install && npm run build")
    print("       chrome://extensions → Developer mode → Load unpacked")
    print("         → select agent/chimera-browser-ext/dist/")
    print("  2. Have any http/https tab open (e.g. https://example.com).")
    print("=" * 72 + "\n")
    print("Waiting for extension hello (120s timeout)...")


def main() -> int:
    relay = BrowserExtRelay.autostart(port=_PINNED_PORT, token=_PINNED_TOKEN)
    try:
        _print_status(relay)
        try:
            relay.wait_for_extension(timeout=120.0)
        except BrowserExtRelayError as exc:
            print(f"\n[FAIL] {exc}", file=sys.stderr)
            print("       Did you paste the JS into the service-worker console?")
            return 1

        print("\n[OK] extension connected (relay handshake works).")
        print("    Now polling for an http/https tab to attach to...")
        print("    Open any regular page (e.g. https://example.com) in your")
        print("    Chrome window. Polling for up to 60 seconds.\n")

        target = None
        deadline = time.time() + 60.0
        while time.time() < deadline:
            try:
                target = relay.attach(url_prefix="http")
                break
            except BrowserExtRelayError as exc:
                if "no tab whose url starts with" not in str(exc):
                    raise
                time.sleep(2.0)
        if target is None:
            print(
                "\n[PARTIAL] Relay connectivity proved (extension hello OK), "
                "but no http/https tab appeared in 60s.",
                file=sys.stderr,
            )
            print(
                "          Connectivity is working — re-run with a real tab "
                "open to also exercise CDP attach + evaluate.",
                file=sys.stderr,
            )
            return 2

        print(f"  attached to tab_id={target.tab_id}, url={target.current_url}")
        result = relay.evaluate(target, "document.title")
        title = result.get("value", "<no value>")
        print(f"  document.title = {title!r}")

        print("\n[OK] browser-ext end-to-end smoke passed.")
        return 0
    finally:
        relay.close()


if __name__ == "__main__":
    raise SystemExit(main())
