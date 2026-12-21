from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest


HERE = Path(__file__).resolve().parent
V66 = HERE.parent
RELATIONSHIP = V66.parent
if str(RELATIONSHIP) not in sys.path:
    sys.path.insert(0, str(RELATIONSHIP))

from v62.review_store import ReviewStore  # noqa: E402
from v65.review_server import make_server  # noqa: E402
from v65.workbench_runtime_v65 import WorkbenchRuntimeV65  # noqa: E402
from v66.launcher_v66 import (  # noqa: E402
    REVISION,
    SERVICE,
    acquire_service,
    existing_service,
    port_has_listener,
)


FORMAL_DATABASE = (
    Path(os.environ.get("LOCALAPPDATA") or Path.home())
    / "DormAgent"
    / "relationship-fitting-room-v43.sqlite3"
)


class _HealthHandler(BaseHTTPRequestHandler):
    payload: dict[str, object] = {}

    def do_GET(self) -> None:
        raw = json.dumps(self.payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, format: str, *args: object) -> None:
        return


class LauncherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not FORMAL_DATABASE.exists():
            raise unittest.SkipTest("formal local archive is unavailable")
        cls.runtime = WorkbenchRuntimeV65(FORMAL_DATABASE)

    def test_existing_v65_service_is_reused_without_starting_another(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = ReviewStore(Path(directory) / "reviews.sqlite3")
            server = make_server(0, runtime=self.runtime, review_store=store)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            port = int(server.server_address[1])
            try:
                self.assertTrue(existing_service(port))
                acquired, url = acquire_service(
                    self.runtime,
                    store,
                    ports=(port,),
                )
                self.assertIsNone(acquired)
                self.assertEqual(url, f"http://127.0.0.1:{port}")
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

    def test_wrong_revision_is_skipped_even_when_service_name_matches(self) -> None:
        class WrongRevision(_HealthHandler):
            payload = {
                "ok": True,
                "service": SERVICE,
                "workbench_revision": "older-workbench",
            }

        server = ThreadingHTTPServer(("127.0.0.1", 0), WrongRevision)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        occupied = int(server.server_address[1])
        try:
            self.assertTrue(port_has_listener(occupied))
            self.assertFalse(existing_service(occupied))
            with tempfile.TemporaryDirectory() as directory:
                store = ReviewStore(Path(directory) / "reviews.sqlite3")
                acquired, url = acquire_service(
                    self.runtime,
                    store,
                    ports=(occupied, 0),
                )
                self.assertIsNotNone(acquired)
                self.assertNotIn(f":{occupied}", url)
                try:
                    self.assertIn(f":{acquired.server_address[1]}", url)
                finally:
                    acquired.server_close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_launcher_is_bound_to_the_current_revision_and_local_files(self) -> None:
        self.assertEqual(
            REVISION,
            "v65-essential-public-condition-workbench-v1",
        )
        command = (V66 / "start_workbench.cmd").read_text(encoding="utf-8")
        entry = (V66 / "start_workbench.pyw").read_text(encoding="utf-8")
        self.assertIn('pythonw "%~dp0start_workbench.pyw"', command)
        self.assertIn('pyw -3 "%~dp0start_workbench.pyw"', command)
        self.assertNotIn("http://example", entry)
        self.assertIn("from launcher_v66 import main", entry)

    def test_freeze_binds_the_launcher_and_the_v65_freeze_is_unchanged(self) -> None:
        manifest_path = (
            V66 / "artifacts" / "development-freeze-v1.json"
        )
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        expected = manifest.pop("manifest_digest")
        canonical = json.dumps(
            manifest,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        self.assertEqual(hashlib.sha256(canonical).hexdigest(), expected)
        self.assertFalse(manifest["real_authorization_granted"])
        self.assertEqual(manifest["real_model_calls"], 0)
        for item in manifest["bound_files"]:
            path = V66 / item["path"]
            self.assertEqual(path.stat().st_size, item["bytes"])
            self.assertEqual(
                hashlib.sha256(path.read_bytes()).hexdigest(),
                item["sha256"],
            )
        v65_freeze = (
            RELATIONSHIP
            / "v65"
            / "artifacts"
            / "development-freeze-v1.json"
        )
        self.assertEqual(
            hashlib.sha256(v65_freeze.read_bytes()).hexdigest(),
            "eeb5cdef30a99b0e63a9498f669b281f47b85d59f083ecc20379d690e2bb3e7d",
        )


if __name__ == "__main__":
    unittest.main()
