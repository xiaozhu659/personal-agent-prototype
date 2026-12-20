from __future__ import annotations

from pathlib import Path
import sys
import threading
import unittest
from urllib.request import urlopen


HERE = Path(__file__).resolve()
V53 = HERE.parent.parent
ROOT = V53.parent
V43 = ROOT / "v43"
APP_JS = V53 / "web" / "app.js"
sys.path[:0] = [str(ROOT), str(V43)]

from local_server import make_server  # noqa: E402
from workbench_runtime import WorkbenchRuntime  # noqa: E402


class V53PresentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = make_server(
            0,
            runtime=WorkbenchRuntime(),
            app_script=APP_JS,
        )
        cls.thread = threading.Thread(
            target=cls.server.serve_forever,
            daemon=True,
        )
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def test_server_serves_isolated_app_script(self) -> None:
        with urlopen(f"{self.base}/app.js", timeout=5) as response:
            self.assertEqual(200, response.status)
            self.assertEqual(APP_JS.read_bytes(), response.read())

    def test_display_keeps_v52_provenance_and_scope_visible(self) -> None:
        source = APP_JS.read_text(encoding="utf-8")
        self.assertIn('for (const version of ["v52", "v51", "v50", "v49", "v47"])', source)
        self.assertIn("entry.question_for_human", source)
        self.assertIn("entry.simulation_rule", source)
        self.assertIn("原定计划模拟期在第", source)
        self.assertIn("复核仍由同一 Flash 完成", source)


if __name__ == "__main__":
    unittest.main()
