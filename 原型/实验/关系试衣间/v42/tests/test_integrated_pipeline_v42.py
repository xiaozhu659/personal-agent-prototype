"""End-to-end, archive, schema and local-diagnostic tests for v42."""

from __future__ import annotations

from contextlib import closing
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
V42_ROOT = HERE.parent
RELATIONSHIP = V42_ROOT.parent
V41_ROOT = RELATIONSHIP / "v41"
V33_ROOT = RELATIONSHIP / "v33"
for _root in (V42_ROOT, V41_ROOT, V33_ROOT):
    if str(_root) not in sys.path:
        sys.path.insert(0, str(_root))

from contract_tooling import (  # noqa: E402
    decision_candidate_json_schema,
    diagnose_decision_candidate,
)
from contracts import DecisionContext  # noqa: E402
from decision_contract import generation_request  # noqa: E402
from integrated_archive import ArchiveError, IntegratedArchive  # noqa: E402
from integrated_pipeline import (  # noqa: E402
    canonical_sha256,
    run_integrated_offline_pipeline,
)
from run_pipeline import run_all  # noqa: E402

_offline_spec = importlib.util.spec_from_file_location(
    "v42_test_v41_offline_ports",
    V41_ROOT / "offline_ports.py",
)
assert _offline_spec is not None and _offline_spec.loader is not None
_offline_ports = importlib.util.module_from_spec(_offline_spec)
sys.modules[_offline_spec.name] = _offline_ports
_offline_spec.loader.exec_module(_offline_ports)
OfflineDecisionGenerator = _offline_ports.OfflineDecisionGenerator
_cases_spec = importlib.util.spec_from_file_location(
    "v42_test_v41_cases",
    V41_ROOT / "cases.py",
)
assert _cases_spec is not None and _cases_spec.loader is not None
v41_cases = importlib.util.module_from_spec(_cases_spec)
sys.modules[_cases_spec.name] = v41_cases
_cases_spec.loader.exec_module(v41_cases)


def _v41_context() -> DecisionContext:
    case = next(
        item
        for item in v41_cases.build_cases()
        if item.scenario.scenario_id == "V41D01"
    )
    actor_id = case.scenario.participant_order[0]
    return DecisionContext(
        actor_id=actor_id,
        round_index=1,
        scenario=case.scenario,
        private_state=case.states[actor_id],
        public_history=(),
        limits=case.limits,
    )


class IntegratedPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.integrated_run = run_integrated_offline_pipeline()

    def test_end_to_end_counts_and_real_stage_wiring(self) -> None:
        run = self.integrated_run
        self.assertEqual(run["counts"], {
            "case_count": 3,
            "timeline_entry_count": 38,
            "dialogue_bubble_count": 18,
            "host_record_count": 20,
            "decision_count": 18,
            "expression_count": 18,
            "arrangement_count": 3,
            "open_item_count": 3,
            "pending_human_count": 2,
        })
        self.assertEqual(
            run["stages"]["v41_decision"]["decision_calls"],
            18,
        )
        self.assertEqual(
            run["stages"]["v41_decision"]["generation_calls"],
            18,
        )
        self.assertEqual(
            run["stages"]["v41_decision"]["review_calls"],
            18,
        )
        self.assertEqual(
            run["stages"]["v35_expression"]["ports"]["generation_calls"],
            18,
        )
        self.assertEqual(
            run["stages"]["v35_expression"]["ports"]["review_calls"],
            18,
        )
        self.assertEqual(
            run["stages"]["v34_life"]["action_counts"],
            {
                "accept_trial": 3,
                "counterpropose": 4,
                "defer": 1,
                "exit": 1,
                "hold_boundary": 2,
                "propose": 6,
                "refuse": 1,
            },
        )
        self.assertEqual(
            run["stages"]["v41_decision"]["provider"],
            "v41-controlled-offline-fixture",
        )
        ports = run["stages"]["v35_expression"]["ports"]
        self.assertIn("offline-v35", ports["generator_id"])
        self.assertIn("offline-v35", ports["reviewer_id"])

    def test_every_dialogue_is_bound_to_one_reviewed_expression(self) -> None:
        seen: set[str] = set()
        for case in self.integrated_run["cases"]:
            for entry in case["timeline"]:
                if entry["channel"] != "dialogue":
                    continue
                decision_id = entry["decision_id"]
                self.assertNotIn(decision_id, seen)
                seen.add(decision_id)
                presentation = entry["public_presentation"]
                view = entry["owner_detail"]["expression_view"]
                self.assertEqual(
                    presentation["text"],
                    view["utterance"]["text"],
                )
                self.assertTrue(
                    presentation["expression_evidence"][
                        "reviewed_by_scripted_fixture"
                    ]
                )
                self.assertFalse(
                    presentation["expression_evidence"]["real_model_output"]
                )
                self.assertFalse(view["host_suffix_appended"])
                self.assertFalse(view["model_text_used_to_choose_labels"])
                self.assertEqual(view["external_model_calls"], 0)
        self.assertEqual(len(seen), 18)

    def test_seals_and_offline_boundary_fail_closed(self) -> None:
        tampered = deepcopy(self.integrated_run)
        tampered["cases"][0]["timeline"][0]["public_presentation"]["text"] += "!"
        tampered.pop("artifact_sha256")
        tampered["artifact_sha256"] = "0" * 64
        with self.assertRaises(Exception) as caught:
            run_all_from_tampered(tampered)
        self.assertIn("摘要", str(caught.exception))

    def test_archive_round_trip_replay_and_duplicate_rejection(self) -> None:
        with tempfile.TemporaryDirectory(prefix="dorm-v42-test-") as temporary:
            database = Path(temporary) / "v42.sqlite3"
            archive = IntegratedArchive(database)
            saved = archive.save_run(self.integrated_run)
            self.assertEqual(saved["case_count"], 3)
            reopened = IntegratedArchive(database)
            metadata = reopened.list_cases()
            self.assertEqual(len(metadata), 3)
            self.assertEqual(
                set(metadata[0]),
                {
                    "case_id",
                    "record_hash",
                    "artifact_sha256",
                    "created_at",
                },
            )
            self.assertNotIn("text", json.dumps(metadata, ensure_ascii=False))
            self.assertEqual(
                [item["artifact_sha256"] for item in reopened.load_all_cases()],
                [item["artifact_sha256"] for item in self.integrated_run["cases"]],
            )
            integrity = reopened.integrity_check()
            self.assertEqual(integrity["status"], "ok")
            self.assertEqual(integrity["timeline_entry_count"], 38)
            replay = reopened.replay("V34LIFE-A")
            self.assertFalse(replay["executes_agents"])
            self.assertEqual(replay["external_model_calls"], 0)
            self.assertEqual(len(replay["steps"]), 16)
            with self.assertRaises(ArchiveError) as caught:
                reopened.save_run(self.integrated_run)
            self.assertEqual(caught.exception.code, "CASE_EXISTS")
            self.assertEqual(reopened.integrity_check()["case_count"], 3)

    def test_archive_detects_case_and_audit_tampering(self) -> None:
        with tempfile.TemporaryDirectory(prefix="dorm-v42-tamper-") as temporary:
            database = Path(temporary) / "v42.sqlite3"
            archive = IntegratedArchive(database)
            archive.save_run(self.integrated_run)
            with closing(sqlite3.connect(database)) as connection:
                connection.execute(
                    "UPDATE integrated_cases SET artifact_json = replace("
                    "artifact_json, '宿舍', '寝室') "
                    "WHERE case_id = 'V34LIFE-A'"
                )
                connection.commit()
            with self.assertRaises(ArchiveError) as caught:
                archive.load_case("V34LIFE-A")
            self.assertEqual(caught.exception.code, "ARCHIVE_TAMPERED")

        with tempfile.TemporaryDirectory(prefix="dorm-v42-audit-") as temporary:
            database = Path(temporary) / "v42.sqlite3"
            archive = IntegratedArchive(database)
            archive.save_run(self.integrated_run)
            with closing(sqlite3.connect(database)) as connection:
                connection.execute(
                    "UPDATE integrated_audit_events SET event_hash = ? "
                    "WHERE event_seq = 1",
                    ("0" * 64,),
                )
                connection.commit()
            with self.assertRaises(ArchiveError) as caught:
                archive.integrity_check()
            self.assertEqual(caught.exception.code, "AUDIT_CHAIN_INVALID")

    def test_run_all_uses_temporary_database_and_returns_public_summary(self) -> None:
        run, summary = run_all()
        self.assertEqual(
            run["artifact_sha256"],
            self.integrated_run["artifact_sha256"],
        )
        self.assertTrue(summary["offline_integrated_chain_completed"])
        self.assertFalse(summary["real_chain_completed"])
        self.assertTrue(summary["archive"]["restart_matches"])
        self.assertFalse(
            summary["archive"]["persistent_user_database_created"]
        )
        self.assertEqual(summary["archive"]["integrity_status"], "ok")
        self.assertNotIn(
            "character_bubble",
            json.dumps(summary, ensure_ascii=False),
        )


class ContractToolingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.context = _v41_context()
        self.request = generation_request(self.context)
        self.valid = json.loads(
            OfflineDecisionGenerator().generate(self.request)
        )

    def test_valid_candidate_is_accepted_and_not_echoed(self) -> None:
        raw = json.dumps(self.valid, ensure_ascii=False)
        report = diagnose_decision_candidate(self.request, raw)
        self.assertTrue(report["accepted"])
        self.assertEqual(report["stage"], "complete")
        self.assertEqual(report["issues"], [])
        self.assertFalse(report["candidate_text_included"])
        self.assertNotIn(self.valid["public_summary"], json.dumps(
            report,
            ensure_ascii=False,
        ))

    def test_null_public_summary_reports_exact_field_path(self) -> None:
        candidate = deepcopy(self.valid)
        candidate["public_summary"] = None
        report = diagnose_decision_candidate(
            self.request,
            json.dumps(candidate, ensure_ascii=False),
        )
        self.assertFalse(report["accepted"])
        self.assertEqual(report["code"], "DECISION_TEXT_INVALID")
        self.assertEqual(report["path"], "public_summary")
        self.assertIn(
            "public_summary",
            {item["path"] for item in report["issues"]},
        )

    def test_leading_space_reports_public_summary_without_leaking_text(self) -> None:
        candidate = deepcopy(self.valid)
        candidate["public_summary"] = "  私有候选正文不应出现在诊断里  "
        report = diagnose_decision_candidate(
            self.request,
            json.dumps(candidate, ensure_ascii=False),
        )
        self.assertFalse(report["accepted"])
        self.assertEqual(report["path"], "public_summary")
        self.assertEqual(report["issues"][0]["detail"], "has_outer_whitespace")
        self.assertNotIn("私有候选正文", json.dumps(
            report,
            ensure_ascii=False,
        ))

    def test_invalid_json_reports_strict_stage_and_location(self) -> None:
        report = diagnose_decision_candidate(
            self.request,
            '{"schema":"x",}',
        )
        self.assertFalse(report["accepted"])
        self.assertEqual(report["stage"], "strict_json")
        self.assertEqual(report["code"], "DECISION_CANDIDATE_INVALID")
        self.assertIn("json_line", report)
        self.assertIn("json_column", report)

    def test_schema_exports_structure_and_action_matrix(self) -> None:
        schema = decision_candidate_json_schema(self.request)
        self.assertEqual(
            schema["$schema"],
            "https://json-schema.org/draft/2020-12/schema",
        )
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(len(schema["required"]), 12)
        self.assertEqual(
            schema["properties"]["action"]["enum"],
            [
                "initiate",
                "propose",
                "counterpropose",
                "ask",
                "defer",
                "refuse",
                "accept_trial",
                "hold_boundary",
                "exit",
            ],
        )
        by_action = {
            item["if"]["properties"]["action"]["const"]: item["then"][
                "properties"
            ]
            for item in schema["allOf"]
        }
        self.assertEqual(
            by_action["propose"]["terms"],
            {"type": "object"},
        )
        self.assertEqual(
            by_action["ask"]["question"],
            {"type": "string"},
        )
        self.assertEqual(
            by_action["ask"]["trial_ready"],
            {"const": False},
        )
        self.assertEqual(
            by_action["hold_boundary"]["boundary"],
            {"type": "object"},
        )
        self.assertEqual(
            schema["properties"]["basis"]["items"][
                "additionalProperties"
            ],
            False,
        )
        self.assertEqual(
            schema["x-authoritative-parser"].split(":")[-1],
            "parse_decision_candidate",
        )

    def test_schema_export_is_deterministic_and_serializable(self) -> None:
        first = decision_candidate_json_schema(self.request)
        second = decision_candidate_json_schema(self.request)
        self.assertEqual(first, second)
        self.assertEqual(
            canonical_sha256(first),
            canonical_sha256(second),
        )
        json.dumps(first, ensure_ascii=False)


def run_all_from_tampered(run: dict) -> None:
    from integrated_pipeline import validate_run

    validate_run(run)


if __name__ == "__main__":
    unittest.main()
