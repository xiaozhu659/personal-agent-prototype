"""In-memory v32 workbench assembled from sealed, owner-reviewed v31 evidence.

No model client or transport is constructed here. The two v31 DPAPI vaults
are decrypted only in memory, validated against the frozen contract, and
replayed through the stored generator/reviewer responses to recover the
default root, first-level branch and nested branch with their real bubbles.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
V24_ROOT = RELATIONSHIP / "v24"
V31_ROOT = RELATIONSHIP / "v31"
for directory in (HERE, V24_ROOT, V31_ROOT):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import evidence_archive  # noqa: E402
from evidence_archive import EvidenceArchiveError, SealedEvidenceArchive  # noqa: E402
from evidence_vault import (  # noqa: E402
    EvidenceVaultError,
    VAULT_ENTROPY,
    validate_evidence_payload,
)
from local_credentials import WindowsDpapiCipher  # noqa: E402
import run_multitimed_development as v31_runner  # noqa: E402


timeline = v31_runner.timeline
v30_runtime = v31_runner.v30_runtime
WORKBENCH_VERSION = "v32-reviewed-expression-timeline-workbench-v1"
EVIDENCE_PRESENTATION_KIND = "v31-reviewed-real-flash-utterance"
TRAJECTORY_LABELS = {
    "root": "默认根",
    "first_branch": "一级分支",
    "nested_branch": "二级分支",
}
HUMAN_OUTCOME = {
    "kind": "owner_overall_manual_approval",
    "summary": "负责人实际阅读十三个真实气泡及三条轨迹后整体通过",
    "individual_ratings_json_present": False,
    "scope": "表情自然度、边界分工和多轨迹适配的整体开发结论",
    "not_claimed": [
        "本人相似度",
        "独立模型裁判",
        "正式留出",
        "生产验收",
    ],
}


class EvidenceWorkbenchError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


class RunNotFoundError(KeyError):
    pass


class StoreIntegrityError(RuntimeError):
    pass


def default_evidence_directory() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / ".dormagent"
    return (
        base
        / "DormAgent"
        / "development"
        / "v31-multitimed-expression"
        / "run-1"
    )


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _canonical_sha256(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _decrypt_payload(
    ciphertext: bytes,
    *,
    cipher: Any,
) -> dict[str, Any]:
    try:
        plaintext = cipher.unprotect(ciphertext, VAULT_ENTROPY)
        if not isinstance(plaintext, bytes):
            raise ValueError("plaintext is not bytes")
        decoded = json.loads(
            plaintext.decode("utf-8"),
            object_pairs_hook=_unique_object,
        )
        return validate_evidence_payload(decoded)
    except EvidenceVaultError:
        raise
    except Exception:
        raise EvidenceWorkbenchError(
            "证据密文无法解密或结构无效",
            code="EVIDENCE_DECRYPT_INVALID",
        ) from None


def _validate_payload_batches(
    payloads: list[dict[str, Any]],
    record: dict[str, Any],
) -> None:
    frozen_cases = record["dialogue_cases"]
    batch_size = record.get("evidence_batch_size")
    if (
        type(batch_size) is not int
        or not 1 <= batch_size <= 8
        or not frozen_cases
    ):
        raise EvidenceWorkbenchError(
            "v31 冻结证据批次合同无效",
            code="EVIDENCE_BATCH_INVALID",
        )
    expected_batches = (
        len(frozen_cases) + batch_size - 1
    ) // batch_size
    if len(payloads) != expected_batches:
        raise EvidenceWorkbenchError(
            "需要 v31 的全部证据批次",
            code="EVIDENCE_BATCH_COUNT_INVALID",
        )
    offset = 0
    first_run_id: str | None = None
    for payload in payloads:
        if payload["freeze_sha256"] != record["freeze_sha256"]:
            raise EvidenceWorkbenchError(
                "证据库与 v31 冻结摘要不匹配",
                code="EVIDENCE_FREEZE_MISMATCH",
            )
        if first_run_id is None:
            first_run_id = payload["run_id"]
        elif payload["run_id"] != first_run_id:
            raise EvidenceWorkbenchError(
                "两批证据的运行编号不一致",
                code="EVIDENCE_BATCH_MISMATCH",
            )
        expected_count = min(batch_size, len(frozen_cases) - offset)
        if len(payload["cases"]) != expected_count:
            raise EvidenceWorkbenchError(
                "证据批次数量与冻结不一致",
                code="EVIDENCE_FREEZE_MISMATCH",
            )
        for within_batch, evidence in enumerate(payload["cases"]):
            frozen = frozen_cases[offset + within_batch]
            if (
                evidence["case_id"] != frozen["case_id"]
                or evidence["sequence"] != within_batch + 1
                or evidence["frame_digest"] != frozen["frame_digest"]
            ):
                raise EvidenceWorkbenchError(
                    "证据案例顺序、编号或台词帧与冻结不一致",
                    code="EVIDENCE_FREEZE_MISMATCH",
                )
        offset += expected_count
    if offset != len(frozen_cases):
        raise EvidenceWorkbenchError(
            "证据未完整覆盖冻结案例",
            code="EVIDENCE_FREEZE_MISMATCH",
        )


def _auto_review(evidence: dict[str, Any]) -> dict[str, Any]:
    raw = evidence["reviewed"]["raw"]
    if not isinstance(raw, str):
        raise EvidenceWorkbenchError(
            "已接纳证据缺少复核原文",
            code="EVIDENCE_REVIEW_INCOMPLETE",
        )
    try:
        report = json.loads(raw)
        assessments = [
            {
                "atom_id": item["atom_id"],
                "relation": item["relation"],
                "note": item.get("note", ""),
            }
            for item in report["atom_assessments"]
        ]
        return {
            "verdict": report["verdict"],
            "scope_relation": report["scope_relation"],
            "strength_relation": report["strength_relation"],
            "speaker_binding": report["speaker_binding"],
            "reality_commitment": report["reality_commitment"],
            "added_material_count": len(report["added_material_claims"]),
            "prohibited_implication_count": len(
                report["prohibited_implications"]
            ),
            "atom_assessments": assessments,
        }
    except Exception:
        raise EvidenceWorkbenchError(
            "已保存复核原文不是可重放的 v31 结构",
            code="EVIDENCE_REVIEW_INVALID",
        ) from None


class EvidenceTimelineStore:
    """Read-only run service backed by one sealed evidence archive."""

    def __init__(
        self,
        *,
        archive_path: str | Path | None = None,
        evidence_directory: str | Path | None = None,
        cipher: Any | None = None,
        freeze_path: Path | None = None,
    ) -> None:
        self.archive = SealedEvidenceArchive(archive_path)
        self.evidence_directory = (
            Path(evidence_directory).expanduser().resolve()
            if evidence_directory is not None
            else default_evidence_directory()
        )
        self.cipher = cipher or WindowsDpapiCipher()
        self.freeze_path = (
            Path(freeze_path).resolve()
            if freeze_path is not None
            else v31_runner.FREEZE_PATH
        )
        self.source_paths = [
            self.evidence_directory / name
            for name in v31_runner.EVIDENCE_FILE_NAMES
        ]
        try:
            self.archive_metadata = self.archive.ensure_imported(
                self.source_paths
            )
        except EvidenceArchiveError as error:
            raise StoreIntegrityError(str(error)) from error
        self._runs: list[dict[str, Any]] = []
        self._runs_by_id: dict[str, dict[str, Any]] = {}
        self._presentations: dict[str, dict[str, Any]] = {}
        self._annotations: dict[tuple[str, str], dict[str, Any]] = {}
        self._run_hashes: dict[str, str] = {}
        self._load_verified_memory()

    def _load_verified_memory(self) -> None:
        sealed = self.archive.load_sealed(
            self.archive_metadata["archive_id"]
        )
        try:
            payloads = [
                _decrypt_payload(row["ciphertext"], cipher=self.cipher)
                for row in sealed
            ]
        except (EvidenceVaultError, EvidenceWorkbenchError) as error:
            raise StoreIntegrityError(
                getattr(error, "code", "EVIDENCE_DECRYPT_INVALID")
            ) from error
        try:
            record = v31_runner.load_freeze(self.freeze_path)
        except Exception as error:
            raise StoreIntegrityError(
                getattr(error, "code", "FREEZE_INVALID")
            ) from error
        try:
            _validate_payload_batches(payloads, record)
        except EvidenceWorkbenchError as error:
            raise StoreIntegrityError(error.code) from error
        assembled = self._assemble(record, payloads)
        self._runs = assembled["runs"]
        self._runs_by_id = {
            run["run_id"]: run for run in self._runs
        }
        self._presentations = assembled["presentations"]
        self._annotations = assembled["annotations"]
        self._run_hashes = {
            run_id: _canonical_sha256(run)
            for run_id, run in self._runs_by_id.items()
        }

    def _assemble(
        self,
        record: dict[str, Any],
        payloads: list[dict[str, Any]],
    ) -> dict[str, Any]:
        evidence_cases = [
            case for payload in payloads for case in payload["cases"]
        ]
        frozen_cases = record["dialogue_cases"]
        if not all(case["accepted"] for case in evidence_cases):
            raise StoreIntegrityError("V31_EVIDENCE_NOT_ALL_ACCEPTED")
        cases_by_frame = {
            frozen["frame_digest"]: evidence
            for frozen, evidence in zip(frozen_cases, evidence_cases)
        }
        trajectories = v31_runner._build_trajectories()
        positions: dict[str, list[tuple[str, str]]] = {}
        for trajectory in trajectories:
            for node in trajectory["source_run"]["nodes"]:
                for action in node["actions"]:
                    action_type = action["structured_action"]["action_type"]
                    if timeline.presentation_mode(action_type) != "dialogue":
                        continue
                    frame = timeline.seal_utterance_frame(action)
                    digest = frame["frame_digest"]
                    if digest not in cases_by_frame:
                        raise StoreIntegrityError("V31_DIALOGUE_CASE_MISSING")
                    positions.setdefault(digest, []).append(
                        (trajectory["run_id"], action["id"])
                    )
        replay_generator = v31_runner._AuditedReplayGenerator(
            cases_by_frame,
            frozen_cases,
        )
        replay_reviewer = v31_runner._AuditedReplayReviewer(cases_by_frame)
        runs: list[dict[str, Any]] = []
        annotations: dict[tuple[str, str], dict[str, Any]] = {}
        presentations: dict[str, dict[str, Any]] = {}
        review_cache = {
            frozen["case_id"]: _auto_review(cases_by_frame[frozen["frame_digest"]])
            for frozen in frozen_cases
        }
        dialogue_positions = 0
        for trajectory in trajectories:
            presented = timeline.present_timeline(
                deepcopy(trajectory["source_run"]),
                replay_generator,
                replay_reviewer,
            )
            timeline.verify_natural_timeline_trace(presented)
            run_id = presented["run_id"]
            presentations[run_id] = {
                "schema": WORKBENCH_VERSION,
                "kind": EVIDENCE_PRESENTATION_KIND,
                "trajectory_key": trajectory["key"],
                "trajectory_label": TRAJECTORY_LABELS[trajectory["key"]],
                "dialogue_text_source": "saved_real_deepseek_flash_evidence",
                "dialogue_text_label": "真实 Flash 已审气泡",
                "host_record_source": "v20_deterministic_host_mechanism",
                "host_record_label": "主机机制记录",
                "structured_action_source": "v20_offline_synthetic_mechanism",
                "mechanism_is_model_autonomous_negotiation": False,
                "generator_model_id": "deepseek-flash",
                "reviewer_model_id": "deepseek-flash",
                "same_model_two_call_review": True,
                "review_model_independence": False,
                "unique_reviewed_cases": len(frozen_cases),
                "external_model_calls_during_workbench_read": 0,
                "key_or_network_access_during_workbench_read": False,
                "human_outcome": deepcopy(HUMAN_OUTCOME),
            }
            for node in presented["nodes"]:
                for action in node["actions"]:
                    if timeline.presentation_mode(
                        action["structured_action"]["action_type"]
                    ) != "dialogue":
                        continue
                    frame = timeline.seal_utterance_frame(action)
                    digest = frame["frame_digest"]
                    frozen = next(
                        item
                        for item in frozen_cases
                        if item["frame_digest"] == digest
                    )
                    case_id = frozen["case_id"]
                    annotations[(run_id, action["id"])] = {
                        "case_id": case_id,
                        "occurrence_count": len(positions[digest]),
                        "representative_action_id": frozen["action"]["id"],
                        "generator_model_id": "deepseek-flash",
                        "reviewer_model_id": "deepseek-flash",
                        "same_model_two_call_review": True,
                        "review_model_independence": False,
                        "verdict": "faithful",
                        "accepted": True,
                        "auto_review": review_cache[case_id],
                        "human_outcome": deepcopy(HUMAN_OUTCOME),
                    }
                    dialogue_positions += 1
            runs.append(presented)
        generated = replay_generator.snapshot()
        reviewed = replay_reviewer.snapshot()
        if (
            dialogue_positions != 27
            or generated["generation_calls"] != 27
            or reviewed["review_calls"] != 27
            or generated["external_model_calls"] != 0
            or reviewed["external_model_calls"] != 0
        ):
            raise StoreIntegrityError("V31_REPLAY_ACCOUNTING_INVALID")
        return {
            "runs": runs,
            "annotations": annotations,
            "presentations": presentations,
        }

    def _created_at(self) -> str:
        # v31 payload creation time is non-sensitive provenance metadata.
        sealed = self.archive.load_sealed(
            self.archive_metadata["archive_id"]
        )
        try:
            payload = _decrypt_payload(
                sealed[0]["ciphertext"],
                cipher=self.cipher,
            )
            return payload["created_at"]
        except Exception as error:
            raise StoreIntegrityError(
                getattr(error, "code", "EVIDENCE_DECRYPT_INVALID")
            ) from error

    def list_runs(self) -> list[dict[str, Any]]:
        created_at = self._created_at()
        items: list[dict[str, Any]] = []
        for run in self._runs:
            summary = v30_runtime.summarize_presented_run(run)
            provenance = self._presentations[run["run_id"]]
            items.append(
                {
                    "run_id": run["run_id"],
                    "kind": "branch" if run.get("parent") else "run",
                    "parent_run_id": (
                        run["parent"]["run_id"]
                        if isinstance(run.get("parent"), dict)
                        else None
                    ),
                    "branch_from_node_id": (
                        run["parent"]["branch_from_node_id"]
                        if isinstance(run.get("parent"), dict)
                        else None
                    ),
                    "created_at": created_at,
                    "trajectory_key": provenance["trajectory_key"],
                    "trajectory_label": provenance["trajectory_label"],
                    "scenario_label": v30_runtime.SCENARIO_LABELS.get(
                        run["config"]["proactive_scenario"],
                        run["config"]["proactive_scenario"],
                    ),
                    "seed": run["config"]["seed"],
                    "evidence_presentation_kind": provenance["kind"],
                    "dialogue_text_source": provenance[
                        "dialogue_text_source"
                    ],
                    **{
                        key: value
                        for key, value in summary.items()
                        if key
                        not in {
                            "run_id",
                            "trace_sha256",
                            "parent_run_id",
                        }
                    },
                }
            )
        return items

    def get(self, run_id: str) -> dict[str, Any]:
        if run_id not in self._runs_by_id:
            raise RunNotFoundError(run_id)
        result = deepcopy(self._runs_by_id[run_id])
        result["evidence_presentation"] = deepcopy(
            self._presentations[run_id]
        )
        for node in result["nodes"]:
            for action in node["actions"]:
                annotation = self._annotations.get((run_id, action["id"]))
                if annotation is not None:
                    action["evidence_review"] = deepcopy(annotation)
        return result

    def summary(self) -> dict[str, Any]:
        evidence_cases = self._annotations
        return {
            "schema": evidence_archive.STORE_SCHEMA,
            "workbench_version": WORKBENCH_VERSION,
            "archive_id": self.archive_metadata["archive_id"],
            "archive_hash": self.archive_metadata["archive_hash"],
            "sealed_batch_count": self.archive_metadata["batch_count"],
            "saved_trajectory_count": len(self._runs),
            "reviewed_unique_case_count": 13,
            "dialogue_position_count": len(evidence_cases),
            "dialogue_text_source": "saved_real_deepseek_flash_evidence",
            "host_records_are_model_generated": False,
            "mechanism_is_model_autonomous_negotiation": False,
            "plaintext_persisted_in_sqlite": False,
            "dpapi_ciphertext_persisted_in_sqlite": True,
            "read_only_workbench": True,
            "external_model_calls": 0,
        }

    def verify_integrity(self) -> dict[str, Any]:
        archive_report = self.archive.verify_integrity()
        errors = list(archive_report["errors"])
        for run_id, expected in self._run_hashes.items():
            actual = _canonical_sha256(self._runs_by_id.get(run_id))
            if actual != expected:
                errors.append(f"in-memory run hash mismatch for {run_id}")
        report = {
            "ok": not errors,
            "schema": evidence_archive.STORE_SCHEMA,
            "workbench_version": WORKBENCH_VERSION,
            "archive": archive_report,
            "checked_runs_in_memory": len(self._run_hashes),
            "checked_dialogue_positions": len(self._annotations),
            "plaintext_persisted_in_sqlite": False,
            "errors": errors,
        }
        return report


__all__ = [
    "EVIDENCE_PRESENTATION_KIND",
    "EvidenceTimelineStore",
    "EvidenceWorkbenchError",
    "HUMAN_OUTCOME",
    "RunNotFoundError",
    "StoreIntegrityError",
    "TRAJECTORY_LABELS",
    "WORKBENCH_VERSION",
    "default_evidence_directory",
]
