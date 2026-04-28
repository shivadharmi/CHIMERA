"""chimera-proxy MITM captures HTTPS traffic.

Complements test_proxy_captures_network.py's HTTP test: stands up a
local HTTPS server, routes httpx through mitmdump with mitmproxy's
generated CA trusted, and asserts the round-trip is captured as a
NetworkEvent with scheme=https.
"""

from __future__ import annotations

import http.server
import os
import shutil
import socket
import socketserver
import ssl
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from chimera.telemetry.proxy_tap import ProxyTap

ADDON_PATH = (
    Path(__file__).resolve().parent.parent.parent
    / "tools" / "chimera-proxy" / "addon.py"
)


def _find_mitmdump() -> str | None:
    path = shutil.which("mitmdump")
    if path:
        return path
    candidate = Path(sys.executable).parent / "mitmdump"
    return str(candidate) if candidate.exists() else None


MITMDUMP = _find_mitmdump()

pytestmark = pytest.mark.skipif(
    MITMDUMP is None, reason="mitmdump not installed (install [runtime] extras)"
)


def _find_free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_for_port(host: str, port: int, timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), 0.5):
                return
        except OSError:
            time.sleep(0.1)
    raise TimeoutError(f"port {host}:{port} never opened within {timeout}s")


class _OkHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        body = b"hello over https"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: Any, **kwargs: Any) -> None:
        pass


def _generate_self_signed_cert(cert_path: Path, key_path: Path) -> None:
    from cryptography import x509  # type: ignore
    from cryptography.x509.oid import NameOID  # type: ignore
    from cryptography.hazmat.primitives import hashes, serialization  # type: ignore
    from cryptography.hazmat.primitives.asymmetric import rsa  # type: ignore
    import datetime

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1"),
    ])
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.datetime.utcnow())
        .not_valid_after(datetime.datetime.utcnow() + datetime.timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName("127.0.0.1"), x509.IPAddress(__import__('ipaddress').ip_address('127.0.0.1'))]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        )
    )


@pytest.fixture
def https_origin(tmp_path):
    cert = tmp_path / "cert.pem"
    key = tmp_path / "key.pem"
    try:
        _generate_self_signed_cert(cert, key)
    except ImportError:
        pytest.skip("cryptography not installed")

    port = _find_free_port()
    server = socketserver.TCPServer(("127.0.0.1", port), _OkHandler)
    ssl_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ssl_ctx.load_cert_chain(certfile=str(cert), keyfile=str(key))
    server.socket = ssl_ctx.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield port
    finally:
        server.shutdown()
        server.server_close()


def test_mitmdump_captures_https_round_trip(tmp_path, https_origin):
    events_path = tmp_path / "events.jsonl"
    proxy_port = _find_free_port()

    env = os.environ.copy()
    env["HOME"] = str(tmp_path)  # isolate mitmproxy config

    assert MITMDUMP is not None
    proc = subprocess.Popen(
        [
            MITMDUMP,
            "-q",
            "-s", str(ADDON_PATH),
            "--set", f"events_path={events_path}",
            "--ssl-insecure",  # accept our self-signed origin cert
            "--listen-host", "127.0.0.1",
            "--listen-port", str(proxy_port),
        ],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env,
    )
    try:
        _wait_for_port("127.0.0.1", proxy_port, timeout=20.0)

        # mitmdump auto-generates its CA in $HOME/.mitmproxy on first run.
        # Wait up to 10s for it to appear, then load it into httpx so
        # verify= works on the proxy leg.
        ca_path = Path(env["HOME"]) / ".mitmproxy" / "mitmproxy-ca-cert.pem"
        deadline = time.time() + 15
        while not ca_path.exists() and time.time() < deadline:
            time.sleep(0.2)
        if not ca_path.exists():
            pytest.skip("mitmproxy CA never materialized")

        import httpx

        proxy_url = f"http://127.0.0.1:{proxy_port}"
        origin_url = f"https://127.0.0.1:{https_origin}/"
        with httpx.Client(
            proxy=proxy_url,
            verify=str(ca_path),
            timeout=10.0,
        ) as client:
            resp = client.get(origin_url)
        assert resp.status_code == 200
        assert resp.text == "hello over https"

        deadline = time.time() + 5.0
        while time.time() < deadline:
            if events_path.exists() and events_path.read_text(encoding="utf-8").strip():
                break
            time.sleep(0.05)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    tap = ProxyTap(events_path)
    events = tap.drain()
    assert events, "no events captured"
    https = [e for e in events if e.url.startswith("https://")]
    assert https, f"no https events: {[e.url for e in events]}"
    evt = https[0]
    assert evt.method == "GET"
    assert evt.status == 200
    assert evt.response_body_excerpt == "hello over https"
