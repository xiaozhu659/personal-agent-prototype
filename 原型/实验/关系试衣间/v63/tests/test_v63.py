from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.request import urlopen


HERE = Path(__file__).resolve().parent
V63 = HERE.parent
RELATIONSHIP = V63.parent
if str(RELATIONSHIP) not in sys.path:
    sys.path.insert(0, str(RELATIONSHIP))

from v62.review_store import ReviewStore  # noqa: E402
from v63.review_server import make_server  # noqa: E402
from v63.workbench_runtime_v63 import (  # noqa: E402
    WorkbenchError,
    WorkbenchRuntimeV63,
)


APP = V63 / "web" / "app.js"
V62_APP = RELATIONSHIP / "v62" / "web" / "app.js"
V62_FREEZE = (
    RELATIONSHIP
    / "v62"
    / "artifacts"
    / "development-freeze-v1.json"
)
FORMAL_DATABASE = (
    Path(os.environ.get("LOCALAPPDATA") or Path.home())
    / "DormAgent"
    / "relationship-fitting-room-v43.sqlite3"
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TermSummaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.node = shutil.which("node")
        if cls.node is None:
            raise unittest.SkipTest("node is required for v63 UI tests")

    def _run(self, terms: dict | None) -> str:
        script = (
            "const api=require(process.env.V63_APP);"
            "const value=JSON.parse(require('fs').readFileSync(0,'utf8'));"
            "process.stdout.write(api.termSummary(value));"
        )
        completed = subprocess.run(
            [self.node, "-e", script],
            input=json.dumps(terms, ensure_ascii=False),
            text=True,
            capture_output=True,
            check=True,
            encoding="utf-8",
            env={**os.environ, "V63_APP": str(APP)},
        )
        return completed.stdout

    def test_real_v62_terms_now_surface_the_registered_action(self) -> None:
        output = self._run({
            "resource": "共享提醒板",
            "start_minute": 1200,
            "end_minute": 1230,
            "scope": "simulation_only",
            "effects": ["simulation_reminder_board"],
            "conditions": [],
        })
        self.assertIn("在共享提醒板上记一条备忘", output)
        self.assertIn("第 1 天 20:00 至 20:30", output)
        self.assertIn("仅限本次模拟", output)
        self.assertNotIn("公开条件", output)
        self.assertNotEqual(output, "共享提醒板")

    def test_every_public_condition_is_preserved_verbatim_in_order(self) -> None:
        conditions = [
            "我保留现实用药提醒的本人决定权；模拟只能生成共享便签，不能向任何现实设备或他人发送提醒。",
            "第二天仍由本人决定是否继续。",
        ]
        output = self._run({
            "resource": "共享提醒板",
            "start_minute": 1200,
            "end_minute": 1230,
            "scope": "simulation_only",
            "effects": ["simulation_reminder_board"],
            "conditions": conditions,
        })
        self.assertIn("公开条件：1. " + conditions[0], output)
        self.assertIn(" 2. " + conditions[1], output)
        self.assertIn("）。公开条件：1. ", output)
        self.assertNotIn("…", output)

    def test_outer_sentence_does_not_duplicate_condition_punctuation(self) -> None:
        output = self._run({
            "resource": "共享提醒板",
            "start_minute": 1200,
            "end_minute": 1230,
            "scope": "simulation_only",
            "effects": ["simulation_reminder_board"],
            "conditions": ["提醒只能由本人处理。"],
        })
        self.assertIn("公开条件：1. 提醒只能由本人处理。", output)
        script = (
            "const api=require(process.env.V63_APP);"
            "const fs=require('fs');const value=fs.readFileSync(0,'utf8');"
            "process.stdout.write(api.finishSentence(value));"
        )
        completed = subprocess.run(
            [self.node, "-e", script],
            input=output,
            text=True,
            capture_output=True,
            check=True,
            encoding="utf-8",
            env={**os.environ, "V63_APP": str(APP)},
        )
        self.assertTrue(completed.stdout.endswith("处理。"))
        self.assertNotIn("。。", completed.stdout)

    def test_all_registered_effects_have_action_centric_labels(self) -> None:
        script = (
            "const api=require(process.env.V63_APP);"
            "process.stdout.write(JSON.stringify(api.EFFECT_LABELS));"
        )
        completed = subprocess.run(
            [self.node, "-e", script],
            text=True,
            capture_output=True,
            check=True,
            encoding="utf-8",
            env={**os.environ, "V63_APP": str(APP)},
        )
        labels = json.loads(completed.stdout)
        self.assertEqual(len(labels), 8)
        for effect, label in labels.items():
            output = self._run({
                "resource": "测试资源",
                "start_minute": 600,
                "end_minute": 660,
                "scope": "simulation_only",
                "effects": [effect],
                "conditions": [],
            })
            self.assertIn(label, output)
            self.assertNotIn("测试资源", output)

    def test_unknown_and_malformed_terms_remain_visible(self) -> None:
        unknown = self._run({
            "resource": "测试资源",
            "effects": ["future_effect"],
            "conditions": [],
            "scope": "simulation_only",
        })
        self.assertIn("未登记效果：future_effect", unknown)
        malformed = self._run({
            "resource": "共享提醒板",
            "effects": "simulation_reminder_board",
            "conditions": "不是列表",
            "scope": "simulation_only",
        })
        self.assertIn("动作记录格式异常", malformed)
        self.assertIn("公开条件记录格式异常", malformed)


class RuntimeAndServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not FORMAL_DATABASE.exists():
            raise unittest.SkipTest("formal local archive is unavailable")
        cls.runtime = WorkbenchRuntimeV63(FORMAL_DATABASE)

    def test_archive_and_frozen_v62_files_are_unchanged(self) -> None:
        self.assertTrue(self.runtime.integrity()["ok"])
        self.assertEqual(
            _sha256(V62_APP),
            "a89df0fd3dd10d53076733830b8021f584693796ad454608ada30b572c65cc7c",
        )
        self.assertEqual(
            _sha256(V62_FREEZE),
            "abd04d67ac6f64c81e7570fabc62151f2cfb3590fb4a0580c2656ba09a4128a4",
        )
        self.assertNotEqual(_sha256(APP), _sha256(V62_APP))

    def test_v63_presentation_manifest_binds_every_served_file(self) -> None:
        manifest_path = (
            V63 / "artifacts" / "development-freeze-v1.json"
        )
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        expected = manifest.pop("manifest_digest")
        canonical = json.dumps(
            manifest,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        self.assertEqual(
            hashlib.sha256(canonical).hexdigest(),
            expected,
        )
        self.assertFalse(manifest["real_authorization_granted"])
        self.assertEqual(manifest["real_model_calls"], 0)
        for item in manifest["bound_files"]:
            path = V63 / item["path"]
            self.assertEqual(path.stat().st_size, item["bytes"])
            self.assertEqual(_sha256(path), item["sha256"])

    def test_runtime_advertises_only_the_new_presentation_revision(self) -> None:
        health = self.runtime.health()
        self.assertEqual(
            health["workbench_revision"],
            "v63-complete-result-terms-workbench-v1",
        )
        self.assertTrue(health["archive_read_only"])
        self.assertTrue(health["complete_result_terms_supported"])
        with self.assertRaises(WorkbenchError) as caught:
            self.runtime.start_or_restore()
        self.assertEqual(caught.exception.code, "V63_ARCHIVE_READ_ONLY")

    def test_server_serves_v63_assets_and_the_real_v62_case_read_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = ReviewStore(Path(directory) / "reviews.sqlite3")
            server = make_server(
                0,
                runtime=self.runtime,
                review_store=store,
            )
            thread = threading.Thread(
                target=server.serve_forever,
                daemon=True,
            )
            thread.start()
            base = f"http://127.0.0.1:{server.server_address[1]}"
            try:
                with urlopen(base + "/api/health", timeout=5) as response:
                    health = json.loads(response.read().decode("utf-8"))
                self.assertEqual(
                    health["workbench_revision"],
                    "v63-complete-result-terms-workbench-v1",
                )
                self.assertEqual(health["case_count"], 12)
                self.assertEqual(health["live_case_count"], 9)
                with urlopen(base + "/", timeout=5) as response:
                    page = response.read().decode("utf-8")
                self.assertIn("只读归档与人工审阅 · v63", page)
                with urlopen(base + "/app.js", timeout=5) as response:
                    app = response.read().decode("utf-8")
                self.assertIn("v63 complete result-terms", app)
                self.assertIn("function termSummary(terms)", app)
                with urlopen(
                    base + "/api/cases/V62LIVE-MIX",
                    timeout=5,
                ) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                self.assertEqual(payload["case"]["case_id"], "V62LIVE-MIX")
                self.assertTrue(
                    payload["case"]["provenance"]["real_model_output"]
                )
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
