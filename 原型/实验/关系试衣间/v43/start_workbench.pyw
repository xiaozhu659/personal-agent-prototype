"""Double-click launcher for the local v43 workbench.

It first looks for the same loopback service, otherwise starts it on the
first free port from 8792 through 8801 and opens the local page. This file
never calls a model or reads an API credential.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import threading
import urllib.error
import urllib.request
import webbrowser


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from local_server import make_server  # noqa: E402
from workbench_runtime import WorkbenchRuntime  # noqa: E402


SERVICE = "relationship-fitting-room-v43-offline-workbench"
REVISION = "v45-handoff-v1"
PORTS = range(8792, 8802)


def existing_service(port: int) -> bool:
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/api/health",
            timeout=0.45,
        ) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (
        OSError,
        ValueError,
        UnicodeDecodeError,
        urllib.error.URLError,
    ):
        return False
    return (
        isinstance(payload, dict)
        and payload.get("ok") is True
        and payload.get("service") == SERVICE
        and payload.get("workbench_revision") == REVISION
    )


def main() -> int:
    runtime = WorkbenchRuntime()
    for port in PORTS:
        if existing_service(port):
            webbrowser.open(f"http://127.0.0.1:{port}")
            return 0
        try:
            server = make_server(port, runtime=runtime)
        except OSError:
            continue
        url = f"http://127.0.0.1:{port}"
        threading.Timer(0.35, webbrowser.open, args=(url,)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
