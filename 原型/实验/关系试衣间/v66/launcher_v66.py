"""Reuse or start the current local v65 workbench without using the network.

The launcher only talks to IPv4 loopback.  It recognizes an already running
copy by both service name and exact workbench revision, skips ports owned by
other programs or older revisions, and otherwise binds the first free port in
the small local range.
"""

from __future__ import annotations

import http.client
import json
from pathlib import Path
import socket
import sys
import threading
import webbrowser


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
if str(RELATIONSHIP) not in sys.path:
    sys.path.insert(0, str(RELATIONSHIP))

from v62.review_store import ReviewStore  # noqa: E402
from v65.review_server import make_server  # noqa: E402
from v65.workbench_runtime_v65 import WorkbenchRuntimeV65  # noqa: E402


SERVICE = "relationship-fitting-room-v43-offline-workbench"
REVISION = "v65-essential-public-condition-workbench-v1"
PORTS = range(8792, 8802)
HEALTH_BODY_LIMIT = 65_536


def health_payload(port: int) -> dict[str, object] | None:
    """Read one small health response directly from the IPv4 loopback."""

    # A cold v65 health check reads the local SQLite archive and can take over
    # one second on Windows, so a sub-second probe would miss a valid service.
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3.0)
    try:
        connection.request("GET", "/api/health")
        response = connection.getresponse()
        if response.status != 200:
            return None
        length_header = response.getheader("Content-Length")
        try:
            length = int(length_header)
        except (TypeError, ValueError):
            return None
        if not 0 < length <= HEALTH_BODY_LIMIT:
            return None
        raw = response.read(length)
        if len(raw) != length:
            return None
        payload = json.loads(raw.decode("utf-8"))
    except (
        OSError,
        ValueError,
        UnicodeDecodeError,
        http.client.HTTPException,
    ):
        return None
    finally:
        connection.close()
    return payload if isinstance(payload, dict) else None


def existing_service(port: int) -> bool:
    payload = health_payload(port)
    return (
        payload is not None
        and payload.get("ok") is True
        and payload.get("service") == SERVICE
        and payload.get("workbench_revision") == REVISION
    )


def port_has_listener(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.15):
            return True
    except OSError:
        return False


def acquire_service(
    runtime: WorkbenchRuntimeV65,
    review_store: ReviewStore,
    ports: range | tuple[int, ...] = PORTS,
) -> tuple[object | None, str]:
    """Return an existing v65 URL or a new loopback server and its URL."""

    for port in ports:
        if port and existing_service(port):
            return None, f"http://127.0.0.1:{port}"
        if port and port_has_listener(port):
            continue
        try:
            server = make_server(
                port,
                runtime=runtime,
                review_store=review_store,
            )
        except OSError:
            continue
        bound_port = int(server.server_address[1])
        return server, f"http://127.0.0.1:{bound_port}"
    raise OSError("没有可用的本机回环端口")


def main() -> int:
    try:
        runtime = WorkbenchRuntimeV65()
        review_store = ReviewStore()
        server, url = acquire_service(runtime, review_store)
    except Exception:
        return 2
    if server is None:
        webbrowser.open(url)
        return 0
    threading.Timer(0.35, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


__all__ = [
    "HEALTH_BODY_LIMIT",
    "PORTS",
    "REVISION",
    "SERVICE",
    "acquire_service",
    "existing_service",
    "health_payload",
    "main",
    "port_has_listener",
]
