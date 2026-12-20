"""Acceptance for the isolated v58 local human-review workbench."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen


HERE = Path(__file__).resolve().parent
V58 = HERE.parent
RELATIONSHIP = V58.parent
if str(RELATIONSHIP) not in sys.path:
    sys.path.insert(0, str(RELATIONSHIP))

from v43.workbench_runtime import WorkbenchError  # noqa: E402
from v43.workbench_runtime import WorkbenchRuntime as V43WorkbenchRuntime  # noqa: E402
from v58.review_server import make_server  # noqa: E402
from v58.review_store import (  # noqa: E402
    CRITERIA,
    ReviewError,
    ReviewStore,
    normalize_review,
)
from v58.workbench_runtime_v58 import WorkbenchRuntimeV58  # noqa: E402


ARTIFACT = "a" * 64
ENTRY = "b" * 64
OTHER_ENTRY = "c" * 64


def _payload(**changes):
    value = {
        "case_id": "V56LIVE-TEST",
        "entry_id": "dialogue-0001",
        "artifact_sha256": ARTIFACT,
        "entry_sha256": ENTRY,
        "verdict": "accepted",
        "criteria": {key: "pass" for key in CRITERIA},
        "note": "时间、边界与气泡都符合这一条合成决定。",
    }
    value.update(changes)
    return value


class ReviewStoreTests(unittest.TestCase):
    def test_save_update_clear_and_reload_are_local(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v58-store-") as temp:
            path = Path(temp) / "reviews.sqlite3"
            store = ReviewStore(path)
            first = store.save(_payload())
            assert first is not None
            self.assertEqual(first["revision"], 1)
            self.assertEqual(first["verdict"], "accepted")
            self.assertTrue(path.is_file())

            criteria = {key: "concern" for key in CRITERIA}
            updated = store.save(_payload(
                verdict="uncertain",
                criteria=criteria,
                note="气泡自然，但时间条件仍需本人判断。",
            ))
            assert updated is not None
            self.assertEqual(updated["revision"], 2)
            self.assertEqual(updated["criteria"], criteria)
            self.assertEqual(
                updated["first_reviewed_at"],
                first["first_reviewed_at"],
            )

            reopened = ReviewStore(path)
            listed = reopened.list()
            self.assertEqual(len(listed), 1)
            self.assertEqual(listed[0]["note"], updated["note"])
            summary = reopened.summary(listed)
            self.assertEqual(summary, {
                "reviewed": 1,
                "accepted": 0,
                "uncertain": 1,
                "rejected": 0,
            })

            cleared = reopened.save(_payload(
                verdict="unreviewed",
                criteria={key: "not_assessed" for key in CRITERIA},
                note="",
            ))
            self.assertIsNone(cleared)
            self.assertEqual(reopened.list(), [])

    def test_invalid_review_shapes_fail_closed(self) -> None:
        invalid = [
            _payload(extra="not allowed"),
            _payload(verdict="maybe"),
            _payload(criteria={"facts_boundaries": "pass"}),
            _payload(note="x" * 2001),
            _payload(artifact_sha256="A" * 64),
            _payload(verdict="unreviewed", note="still has a note",
                     criteria={key: "not_assessed" for key in CRITERIA}),
            _payload(verdict="unreviewed", note="",
                     criteria={key: "pass" for key in CRITERIA}),
        ]
        for value in invalid:
            with self.subTest(value=value):
                with self.assertRaises(ReviewError):
                    normalize_review(value)


class FakeRuntime:
    def __init__(self) -> None:
        self.archive = {
            "case_id": "V56LIVE-TEST",
            "artifact_sha256": ARTIFACT,
            "timeline": [
                {
                    "entry_id": "dialogue-0001",
                    "entry_sha256": ENTRY,
                    "channel": "dialogue",
                    "source_kind": "public_decision",
                },
                {
                    "entry_id": "host-0001",
                    "entry_sha256": OTHER_ENTRY,
                    "channel": "host_record",
                    "source_kind": "arrangement_created",
                },
            ],
        }

    def case(self, case_id):
        if case_id != self.archive["case_id"]:
            raise WorkbenchError("case missing", code="CASE_NOT_FOUND")
        return deepcopy(self.archive)


class ReviewHttpTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="v58-http-")
        self.runtime = FakeRuntime()
        self.store = ReviewStore(Path(self.temp.name) / "reviews.sqlite3")
        self.server = make_server(
            0,
            runtime=self.runtime,
            review_store=self.store,
        )
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            daemon=True,
        )
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.temp.cleanup()

    def request(self, method, path, payload=None):
        data = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            data = (
                payload
                if isinstance(payload, bytes)
                else json.dumps(payload, ensure_ascii=False).encode("utf-8")
            )
            headers["Content-Type"] = "application/json"
        request = Request(
            self.base + path,
            data=data,
            headers=headers,
            method=method,
        )
        try:
            with urlopen(request, timeout=5) as response:
                return response.status, dict(response.headers), response.read()
        except HTTPError as error:
            try:
                return error.code, dict(error.headers), error.read()
            finally:
                error.close()

    def json_request(self, method, path, payload=None):
        status, headers, raw = self.request(method, path, payload)
        return status, headers, json.loads(raw.decode("utf-8"))

    def test_static_page_exposes_review_controls(self) -> None:
        status, _headers, raw = self.request("GET", "/")
        html = raw.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn('id="review-button"', html)
        self.assertIn('id="export-reviews-button"', html)
        self.assertIn("v58", html)

    def test_review_round_trip_binding_export_and_clear(self) -> None:
        status, _headers, initial = self.json_request("GET", "/api/reviews")
        self.assertEqual(status, 200)
        self.assertEqual(initial["reviews"], [])

        status, _headers, saved = self.json_request(
            "POST",
            "/api/reviews",
            _payload(),
        )
        self.assertEqual(status, 200)
        self.assertEqual(saved["review"]["revision"], 1)
        self.assertEqual(saved["summary"]["accepted"], 1)
        self.assertFalse(saved["archive_changed"])
        self.assertEqual(
            self.runtime.case("V56LIVE-TEST")["artifact_sha256"],
            ARTIFACT,
        )

        updated = deepcopy(_payload())
        updated["verdict"] = "rejected"
        updated["criteria"]["bubble_fidelity"] = "reject"
        updated["note"] = "气泡加入了一个未被主机接纳的现实承诺。"
        status, _headers, saved = self.json_request(
            "POST",
            "/api/reviews",
            updated,
        )
        self.assertEqual(status, 200)
        self.assertEqual(saved["review"]["revision"], 2)
        self.assertEqual(saved["summary"]["rejected"], 1)

        status, headers, raw = self.request("GET", "/api/reviews/export")
        self.assertEqual(status, 200)
        self.assertIn(
            "attachment",
            headers.get("Content-Disposition", ""),
        )
        exported = json.loads(raw.decode("utf-8"))
        self.assertEqual(
            exported["schema"],
            "relationship-fitting-room-v58-human-review-export-v1",
        )
        self.assertTrue(exported["contains_free_text_notes"])
        self.assertEqual(exported["summary"]["rejected"], 1)
        self.assertEqual(len(exported["reviews"]), 1)

        cleared = _payload(
            verdict="unreviewed",
            criteria={key: "not_assessed" for key in CRITERIA},
            note="",
        )
        status, _headers, result = self.json_request(
            "POST",
            "/api/reviews",
            cleared,
        )
        self.assertEqual(status, 200)
        self.assertIsNone(result["review"])
        self.assertEqual(result["summary"]["reviewed"], 0)

    def test_stale_host_and_invalid_json_are_rejected(self) -> None:
        stale = _payload(artifact_sha256="d" * 64)
        status, _headers, result = self.json_request(
            "POST",
            "/api/reviews",
            stale,
        )
        self.assertEqual(status, 409)
        self.assertEqual(result["error"]["code"], "REVIEW_CASE_DRIFT")

        host = _payload(
            entry_id="host-0001",
            entry_sha256=OTHER_ENTRY,
        )
        status, _headers, result = self.json_request(
            "POST",
            "/api/reviews",
            host,
        )
        self.assertEqual(status, 400)
        self.assertEqual(
            result["error"]["code"],
            "REVIEW_ENTRY_NOT_REVIEWABLE",
        )

        status, _headers, result = self.json_request(
            "POST",
            "/api/reviews",
            b"{not-json",
        )
        self.assertEqual(status, 400)
        self.assertEqual(result["error"]["code"], "REVIEW_JSON_INVALID")
        self.assertEqual(self.store.list(), [])

    def test_archive_start_endpoint_is_closed(self) -> None:
        status, _headers, result = self.json_request("POST", "/api/start", {})
        self.assertEqual(status, 405)
        self.assertEqual(
            result["error"]["code"],
            "ONLY_REVIEWS_ARE_WRITABLE",
        )


class RuntimeCompatibilityTests(unittest.TestCase):
    def test_v58_health_keeps_v57_archive_reader(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v58-runtime-") as temp:
            runtime = WorkbenchRuntimeV58(Path(temp) / "archive.sqlite3")
            health = runtime.health()
            self.assertEqual(
                health["workbench_revision"],
                "v58-human-review-v1",
            )
            self.assertTrue(health["human_review_supported"])
            self.assertTrue(health["actor_consistency_guard_supported"])
            self.assertFalse(health["real_model_output"])
            self.assertTrue(health["archive_read_only"])
            with self.assertRaises(WorkbenchError) as caught:
                runtime.start_or_restore()
            self.assertEqual(caught.exception.code, "V58_ARCHIVE_READ_ONLY")

    def test_review_round_trip_leaves_runtime_archive_bytes_unchanged(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v58-archive-isolation-") as temp:
            root = Path(temp)
            archive_path = root / "archive.sqlite3"
            review_path = root / "reviews.sqlite3"

            seed_runtime = V43WorkbenchRuntime(archive_path)
            state = seed_runtime.start_or_restore()
            self.assertGreater(state["case_count"], 0)
            runtime = WorkbenchRuntimeV58(archive_path)

            case = None
            entry = None
            for overview in state["cases"]:
                candidate = runtime.case(overview["case_id"])
                reviewable = [
                    item for item in candidate["timeline"]
                    if item.get("channel") == "dialogue"
                    and item.get("source_kind") == "public_decision"
                ]
                if reviewable:
                    case = candidate
                    entry = reviewable[0]
                    break
            self.assertIsNotNone(case)
            self.assertIsNotNone(entry)
            assert case is not None
            assert entry is not None

            before = hashlib.sha256(archive_path.read_bytes()).hexdigest()
            review = {
                "case_id": case["case_id"],
                "entry_id": entry["entry_id"],
                "artifact_sha256": case["artifact_sha256"],
                "entry_sha256": entry["entry_sha256"],
                "verdict": "uncertain",
                "criteria": {
                    key: "concern" for key in CRITERIA
                },
                "note": "只写入独立人工审阅库，不改动模拟归档。",
            }
            store = ReviewStore(review_path)
            saved = store.save(review)
            assert saved is not None
            self.assertEqual(saved["revision"], 1)
            self.assertEqual(
                hashlib.sha256(archive_path.read_bytes()).hexdigest(),
                before,
            )

            restarted_runtime = WorkbenchRuntimeV58(archive_path)
            self.assertTrue(restarted_runtime.integrity()["ok"])
            self.assertEqual(
                restarted_runtime.case(case["case_id"])["artifact_sha256"],
                case["artifact_sha256"],
            )
            restarted_store = ReviewStore(review_path)
            self.assertEqual(restarted_store.list()[0]["note"], review["note"])
            self.assertEqual(
                hashlib.sha256(archive_path.read_bytes()).hexdigest(),
                before,
            )


if __name__ == "__main__":
    unittest.main()
