"""v31 Flash expression preparation and offline multi-trajectory runner.

The v30 default root, one first-level branch and one nested branch provide
27 dialogue positions. Identical sealed utterance frames are executed once,
giving 13 unique cases and at most 13 generator plus 13 reviewer calls.

No command performs a real network call without explicit owner authorization.
The offline command uses scripted fake transports only. The live path requires
the exact v31 marker, saved-key or injected credentials, an untouched freeze,
unused v31 ledgers, a new run directory and sufficient conservative budget.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
from typing import Any, Callable


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[3]
PROTOTYPE = HERE.parents[2]
RELATIONSHIP = HERE.parent
V18_ROOT = RELATIONSHIP / "v18"
V20_ROOT = RELATIONSHIP / "v20"
V22_ROOT = RELATIONSHIP / "v22"
V23_ROOT = RELATIONSHIP / "v23"
V24_ROOT = RELATIONSHIP / "v24"
V25_ROOT = RELATIONSHIP / "v25"
V28_ROOT = RELATIONSHIP / "v28"
V29_ROOT = RELATIONSHIP / "v29"
V30_ROOT = RELATIONSHIP / "v30"
OPEN_SOURCE_V22 = HERE.parents[1] / "开源分身" / "v22"
for directory in (
    PROTOTYPE,
    V24_ROOT,
    V20_ROOT,
    V30_ROOT,
    V28_ROOT,
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import runtime as v30_runtime  # noqa: E402

# v30 runtime reorders its dependency directories. Keep the v31 directory
# first so its own adapter and execution modules cannot resolve to v28.
if str(HERE) in sys.path:
    sys.path.remove(str(HERE))
sys.path.insert(0, str(HERE))

import natural_adapters  # noqa: E402
import trajectory_execution  # noqa: E402
from evidence_vault import (  # noqa: E402
    EvidenceVault,
    EvidenceVaultError,
    VAULT_SCHEMA,
    empty_evidence_payload,
    new_run_id,
    utc_now,
)
from offline_fixture_ports import (  # noqa: E402
    OfflineAtomEchoUtteranceGenerator,
    OfflineFaithfulUtteranceReviewer,
)

# Importing the adapters installs the shared budget reader's module path.
from fidelity_adapters import budget_inventory  # noqa: E402


timeline = v30_runtime.timeline
AUTHORIZATION = natural_adapters.AUTHORIZATION
ARTIFACTS = HERE / "artifacts"
FREEZE_PATH = ARTIFACTS / "development-freeze-v1.json"
OFFLINE_PATH = ARTIFACTS / "offline-development-rehearsal-v1.json"
FREEZE_FORMAT = "relationship-fitting-room-v31-multitimed-bubble-freeze-v1"
PLAN_FORMAT = "relationship-fitting-room-v31-multitimed-bubble-plan-v1"
OFFLINE_FORMAT = "relationship-fitting-room-v31-offline-multitimed-rehearsal-v1"
REPORT_FORMAT = "relationship-fitting-room-v31-controlled-multitimed-report-v1"
CATALOG_ID = "v31-default-root-first-branch-nested-branch-dialogue-bubbles"
MAX_RUN_CAP_CNY = Decimal("3.00")
OFFLINE_SYNTHETIC_KEY = "sk-v31-offline-fixture-00000001"
EVIDENCE_BATCH_SIZE = 8
EVIDENCE_FILE_NAMES = (
    "wording-evidence-batch-01.dpapi",
    "wording-evidence-batch-02.dpapi",
)
FATAL_RESULT_CODES = frozenset(
    {
        "AUTHORIZATION_INVALID",
        "BUDGET_LIMIT",
        "CREDENTIAL_INVALID",
        "LEDGER_BLOCKED",
        "LEDGER_INCOMPLETE",
        "LEDGER_INVALID",
        "LEDGER_LOCKED",
        "LEDGER_PENDING",
        "LEDGER_POLICY",
        "LIVE_AUTHORIZATION_REQUIRED",
        "MODEL_USAGE_UNVERIFIED",
        "OUTPUT_INCOMPLETE",
        "REQUEST_LIMIT",
        "RESPONSE_UNVERIFIED",
        "TRANSPORT_UNCERTAIN",
    }
)

ROOT_CONFIG = {
    "proactive_scenario": "discussion-delay-40",
    "seed": 1,
}
LOW_COOPERATION = [
    {
        "actor_id": "synthetic-tang",
        "traits": {"fairness": 0.05, "generosity": 0.05},
    }
]
HIGH_COOPERATION = [
    {
        "actor_id": "synthetic-tang",
        "traits": {"fairness": 0.85, "generosity": 0.85},
    }
]
EXPECTED_BY_MODE = {
    "root": {"dialogue": 7, "host_record": 13},
    "first_branch": {"dialogue": 9, "host_record": 15},
    "nested_branch": {"dialogue": 11, "host_record": 13},
}


class DevelopmentError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def boundary_metadata() -> dict[str, Any]:
    return {
        "contract_version": "v31-multi-trajectory-development-runner",
        "source_decision_owner": "v20_structured_action",
        "timeline_presentation_owner": "v28_contract_extended_privately_by_v30",
        "trajectory_scope": ["root", "first_branch", "nested_branch"],
        "deduplication_key": "sealed_utterance_frame_digest",
        "generation_exposes_private_reason": False,
        "generation_exposes_host_labels_or_scope": False,
        "host_records_never_call_models": True,
        "labels_source": "host_structured_decision_only",
        "model_text_used_to_choose_labels": False,
        "boundary_note_in_speech_bubble": False,
        "legacy_v20_public_text_used_as_bubble": False,
        "same_flash_model_two_call_review": True,
        "review_model_independence": False,
        "offline_scripted_ports_do_not_judge_semantics": True,
    }


def _build_trajectories() -> list[dict[str, Any]]:
    root = v30_runtime.run_offline_timeline("run-0000000030", ROOT_CONFIG)
    first = v30_runtime.branch_offline_timeline(
        v30_runtime.restore_source_artifact(root),
        run_id="branch-0000000001",
        from_node="N01",
        changes=LOW_COOPERATION,
    )
    nested = v30_runtime.branch_offline_timeline(
        v30_runtime.restore_source_artifact(first),
        run_id="branch-8000000001",
        from_node="N06",
        changes=HIGH_COOPERATION,
    )
    rows = [
        ("root", root),
        ("first_branch", first),
        ("nested_branch", nested),
    ]
    trajectories: list[dict[str, Any]] = []
    for key, bundle in rows:
        source = deepcopy(bundle["source_run"])
        if (
            source.get("schema") != timeline.SOURCE_SCHEMA
            or source.get("run_id") != bundle["presented_run"]["run_id"]
            or source.get("trace_sha256")
            != bundle["presented_run"]["source_trace_sha256"]
        ):
            raise DevelopmentError(
                "v30 轨迹源运行或摘要无效",
                code="SOURCE_RUN_INVALID",
            )
        parent = source.get("parent")
        trajectories.append(
            {
                "key": key,
                "source_run": source,
                "run_id": source["run_id"],
                "parent_run_id": (
                    parent.get("run_id") if isinstance(parent, dict) else None
                ),
                "branch_from_node_id": (
                    parent.get("branch_from_node_id")
                    if isinstance(parent, dict)
                    else None
                ),
                "source_trace_sha256": source["trace_sha256"],
            }
        )
    return trajectories


def _reviewer_upper_bound_request(action: dict[str, Any]) -> dict[str, Any]:
    placeholder = "测" * 300
    bundle = timeline.TimelineUtteranceBundle(
        frame=timeline.seal_utterance_frame(action),
        candidate_text=placeholder,
        candidate_digest="f" * 64,
        rendered_text=placeholder,
    )
    return timeline.review_request(action, bundle)


def _analyse() -> dict[str, Any]:
    trajectories = _build_trajectories()
    cases_by_frame: dict[str, dict[str, Any]] = {}
    cases: list[dict[str, Any]] = []
    inventories: list[dict[str, Any]] = []
    position_counts = {"dialogue": 0, "host_record": 0}
    for trajectory in trajectories:
        key = trajectory["key"]
        actions: list[dict[str, Any]] = []
        counts = {"dialogue": 0, "host_record": 0}
        seen_action_ids: set[str] = set()
        for node in trajectory["source_run"].get("nodes", []):
            for action in node.get("actions", []):
                action_id = action.get("id")
                if not isinstance(action_id, str) or action_id in seen_action_ids:
                    raise DevelopmentError(
                        "源运行行动编号无效或重复",
                        code="SOURCE_INVENTORY_INVALID",
                    )
                seen_action_ids.add(action_id)
                contract = action.get("structured_action")
                action_type = (
                    contract.get("action_type")
                    if isinstance(contract, dict)
                    else None
                )
                try:
                    mode = timeline.presentation_mode(action_type)
                except timeline.TimelinePresentationError:
                    raise DevelopmentError(
                        "源运行含未登记呈现方式的行动",
                        code="SOURCE_INVENTORY_INVALID",
                    ) from None
                counts[mode] += 1
                position_counts[mode] += 1
                row: dict[str, Any] = {
                    "trajectory": key,
                    "action_id": action_id,
                    "actor_id": action["actor_id"],
                    "action_type": action_type,
                    "mode": mode,
                    "action_digest": timeline.canonical_sha256(action),
                }
                if mode == "dialogue":
                    try:
                        frame = timeline.seal_utterance_frame(action)
                    except timeline.TimelinePresentationError:
                        raise DevelopmentError(
                            "对话行动不能封存台词帧",
                            code="SOURCE_INVENTORY_INVALID",
                        ) from None
                    digest = frame["frame_digest"]
                    if digest in cases_by_frame:
                        case = cases_by_frame[digest]
                        if timeline.generation_request(
                            case["action"]
                        ) != timeline.generation_request(action):
                            raise DevelopmentError(
                                "相同台词帧对应不同生成请求",
                                code="DEDUPLICATION_INVALID",
                            )
                        case["occurrences"].append(
                            {
                                "trajectory": key,
                                "action_id": action_id,
                            }
                        )
                    else:
                        case = {
                            "case_id": f"V31C{len(cases) + 1:04d}",
                            "representative_trajectory": key,
                            "representative_action_id": action_id,
                            "frame_digest": digest,
                            "action": deepcopy(action),
                            "occurrences": [
                                {
                                    "trajectory": key,
                                    "action_id": action_id,
                                }
                            ],
                        }
                        cases_by_frame[digest] = case
                        cases.append(case)
                    row["frame_digest"] = digest
                    row["case_id"] = cases_by_frame[digest]["case_id"]
                actions.append(row)
        if counts != EXPECTED_BY_MODE[key]:
            raise DevelopmentError(
                f"{key} 行动清单与 v30 演示不一致",
                code="SOURCE_INVENTORY_INVALID",
            )
        inventories.append(
            {
                "trajectory": key,
                "run_id": trajectory["run_id"],
                "parent_run_id": trajectory["parent_run_id"],
                "branch_from_node_id": trajectory["branch_from_node_id"],
                "source_trace_sha256": trajectory["source_trace_sha256"],
                "source_action_count": len(actions),
                "source_by_mode": deepcopy(counts),
                "actions": actions,
            }
        )

    generator_total = Decimal("0")
    reviewer_upper_total = Decimal("0")
    case_plan_rows: list[dict[str, Any]] = []
    for case in cases:
        action = case["action"]
        generation_object = timeline.generation_request(action)
        generation_body = natural_adapters.generator_request_body(
            generation_object
        )
        generation_held = natural_adapters.generator_reservation(
            len(generation_body)
        )
        review_body = natural_adapters.reviewer_request_body(
            _reviewer_upper_bound_request(action)
        )
        review_held = natural_adapters.reviewer_reservation(len(review_body))
        generator_total += generation_held
        reviewer_upper_total += review_held
        case["plan"] = {
            "case_id": case["case_id"],
            "frame_digest": case["frame_digest"],
            "representative_trajectory": case["representative_trajectory"],
            "representative_action_id": case["representative_action_id"],
            "occurrences": deepcopy(case["occurrences"]),
            "generation_request_canonical_sha256": timeline.canonical_sha256(
                generation_object
            ),
            "generation_request_bytes": len(generation_body),
            "generation_reservation_cny": str(generation_held),
            "generation_request_digest": hashlib.sha256(
                generation_body
            ).hexdigest(),
            "reviewer_upper_bound_request_bytes": len(review_body),
            "reviewer_upper_bound_reservation_cny": str(review_held),
            "reviewer_upper_bound_request_digest": hashlib.sha256(
                review_body
            ).hexdigest(),
            "planned_generator_calls": 1,
            "planned_reviewer_calls": 1,
        }
        case_plan_rows.append(deepcopy(case["plan"]))

    combined = generator_total + reviewer_upper_total
    if (
        generator_total > natural_adapters.MAX_PORT_RUN_CAP_CNY
        or reviewer_upper_total > natural_adapters.MAX_PORT_RUN_CAP_CNY
        or combined > MAX_RUN_CAP_CNY
    ):
        raise DevelopmentError(
            "v31 计划超过保守预算硬上限",
            code="BUDGET_LIMIT",
        )
    plan = {
        "format": PLAN_FORMAT,
        "catalog_id": CATALOG_ID,
        "trajectory_inventory": inventories,
        "source_action_positions": sum(position_counts.values()),
        "source_positions_by_mode": deepcopy(position_counts),
        "dialogue_positions": position_counts["dialogue"],
        "host_record_positions_not_executed": position_counts["host_record"],
        "unique_dialogue_cases": len(cases),
        "deduplicated_dialogue_positions_saved": (
            position_counts["dialogue"] - len(cases)
        ),
        "boundary": boundary_metadata(),
        "generator": {
            "provider_id": natural_adapters.GENERATOR_PROVIDER_ID,
            "model_id": natural_adapters.GENERATOR_MODEL_ID,
            "max_calls": len(cases),
            "max_output_tokens_per_request": (
                natural_adapters.GENERATOR_MAX_OUTPUT_TOKENS
            ),
            "conservative_reservation_cny": str(generator_total),
            "run_cap_cny": str(generator_total),
        },
        "reviewer": {
            "reviewer_id": natural_adapters.REVIEWER_ID,
            "model_id": natural_adapters.REVIEWER_MODEL_ID,
            "max_calls": len(cases),
            "max_output_tokens_per_request": (
                natural_adapters.REVIEWER_MAX_OUTPUT_TOKENS
            ),
            "conservative_reservation_cny": str(reviewer_upper_total),
            "run_cap_cny": str(reviewer_upper_total),
            "planning_basis": "worst_case_300_character_bubble_per_unique_case",
        },
        "max_external_model_calls": len(cases) * 2,
        "combined_conservative_reservation_cny": str(combined),
        "combined_run_cap_cny": str(MAX_RUN_CAP_CNY),
        "cases": case_plan_rows,
    }
    trajectory_metadata = [
        {
            "key": trajectory["key"],
            "run_id": trajectory["run_id"],
            "parent_run_id": trajectory["parent_run_id"],
            "branch_from_node_id": trajectory["branch_from_node_id"],
            "source_trace_sha256": trajectory["source_trace_sha256"],
        }
        for trajectory in trajectories
    ]
    return {
        "trajectories": trajectories,
        "trajectory_metadata": trajectory_metadata,
        "cases": cases,
        "plan": plan,
    }


def source_hashes() -> dict[str, str]:
    paths = [
        HERE / "natural_adapters.py",
        HERE / "trajectory_execution.py",
        HERE / "run_multitimed_development.py",
        V30_ROOT / "runtime.py",
        V30_ROOT / "presentation_adapter.py",
        V29_ROOT / "runtime.py",
        V28_ROOT / "timeline_presentation.py",
        V28_ROOT / "offline_fixture_ports.py",
        V20_ROOT / "engine.py",
        V20_ROOT / "contracts.py",
        V20_ROOT / "generation_port.py",
        V20_ROOT / "typed_expression.py",
        V18_ROOT / "engine.py",
        V18_ROOT / "contracts.py",
        V18_ROOT / "scenarios.py",
        RELATIONSHIP / "v17" / "engine.py",
        V25_ROOT / "revision_adapters.py",
        V23_ROOT / "fidelity_adapters.py",
        V22_ROOT / "fidelity_contract.py",
        V24_ROOT / "evidence_vault.py",
        OPEN_SOURCE_V22 / "v22_client.py",
        PROTOTYPE / "model_profiles.py",
        PROTOTYPE / "deepseek_client.py",
        PROTOTYPE / "local_credentials.py",
    ]
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise FileNotFoundError("v31 绑定源码缺失：" + ", ".join(missing))
    return {
        str(path.relative_to(PROJECT)).replace("\\", "/"): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in sorted(paths)
    }


def _expected_freeze_body() -> dict[str, Any]:
    analysis = _analyse()
    plan = analysis["plan"]
    return {
        "format": FREEZE_FORMAT,
        "catalog_id": CATALOG_ID,
        "fresh_development_only": True,
        "real_profile_or_key_access": False,
        "formal_holdout": False,
        "authorization_marker": AUTHORIZATION,
        "live_requires_separate_authorization": True,
        "real_model_calls_executed": 0,
        "evidence_vault_schema": VAULT_SCHEMA,
        "evidence_batch_size": EVIDENCE_BATCH_SIZE,
        "trajectories": analysis["trajectory_metadata"],
        "dialogue_cases": analysis["cases"],
        "plan": plan,
        "source_hashes": source_hashes(),
    }


def development_plan() -> dict[str, Any]:
    return _analyse()["plan"]


def create_freeze() -> dict[str, Any]:
    record = _expected_freeze_body()
    record["freeze_sha256"] = timeline.canonical_sha256(record)
    return record


def verify_freeze(record: object) -> list[dict[str, Any]]:
    if not isinstance(record, dict) or "freeze_sha256" not in record:
        raise DevelopmentError("v31 冻结结构无效", code="FREEZE_INVALID")
    supplied_digest = record.get("freeze_sha256")
    body = {
        key: value for key, value in record.items() if key != "freeze_sha256"
    }
    if supplied_digest != timeline.canonical_sha256(body):
        raise DevelopmentError("v31 冻结摘要不一致", code="FREEZE_TAMPERED")
    expected = _expected_freeze_body()
    if body != expected:
        raise DevelopmentError(
            "v31 冻结内容、三条轨迹或源码已漂移",
            code="FREEZE_DRIFT",
        )
    return deepcopy(record["dialogue_cases"])


def load_freeze(path: Path = FREEZE_PATH) -> dict[str, Any]:
    try:
        record = json.loads(
            Path(path).read_text(encoding="utf-8"),
            object_pairs_hook=_unique_object,
        )
    except (OSError, ValueError, TypeError):
        raise DevelopmentError("v31 冻结无法读取", code="FREEZE_INVALID") from None
    verify_freeze(record)
    return record


def write_new(path: Path, value: object) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def checkpoint(path: Path, value: object) -> None:
    path = Path(path)
    temporary = path.with_name(
        f".{path.name}.{os.getpid()}.{secrets.token_hex(8)}.tmp"
    )
    try:
        with temporary.open("x", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class ProcessLocalRehearsalCipher:
    """Process-local fake cipher used only for offline wiring checks."""

    def __init__(self) -> None:
        self._values: dict[bytes, bytes] = {}

    def protect(self, plaintext: bytes, entropy: bytes) -> bytes:
        token = (
            "v31-process-local-rehearsal-not-cryptography-"
            + secrets.token_hex(16)
        ).encode("ascii")
        self._values[token] = bytes(plaintext)
        return token

    def unprotect(self, ciphertext: bytes, entropy: bytes) -> bytes:
        if ciphertext not in self._values:
            raise EvidenceVaultError(
                "v31 离线演练密文不可读取",
                code="REHEARSAL_CIPHER_MISSING",
            )
        return self._values[ciphertext]


def default_ledger_paths(root: Path | None = None) -> tuple[Path, Path]:
    return natural_adapters.default_ledger_paths(root)


class _ScriptedModelTransport:
    def __init__(self) -> None:
        self.posts = 0

    def _decode(self, body: bytes) -> tuple[str, dict[str, Any]]:
        envelope = json.loads(body.decode("utf-8"))
        request = json.loads(envelope["messages"][1]["content"])
        return envelope["model"], request

    def _response(
        self,
        *,
        body: bytes,
        model_id: str,
        content: str,
        completion_tokens: int,
    ) -> bytes:
        return json.dumps(
            {
                "model": model_id,
                "choices": [
                    {
                        "message": {"content": content},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": min(len(body), 100),
                    "completion_tokens": completion_tokens,
                },
                "system_fingerprint": "v31-offline-scripted-transport",
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")


class ScriptedGeneratorTransport(_ScriptedModelTransport):
    def __init__(self) -> None:
        super().__init__()
        self._fixture = OfflineAtomEchoUtteranceGenerator()

    def post(self, url, body, headers, timeout):
        self.posts += 1
        model, request = self._decode(body)
        if (
            model != natural_adapters.GENERATOR_MODEL_ID
            or request.get("schema") != timeline.GENERATION_SCHEMA
        ):
            raise AssertionError("脚本运输收到的 v31 生成请求不符")
        content = self._fixture.generate(request)
        return self._response(
            body=body,
            model_id=natural_adapters.GENERATOR_MODEL_ID,
            content=content,
            completion_tokens=80,
        )


class ScriptedReviewerTransport(_ScriptedModelTransport):
    def __init__(self) -> None:
        super().__init__()
        self._fixture = OfflineFaithfulUtteranceReviewer()

    def post(self, url, body, headers, timeout):
        self.posts += 1
        model, request = self._decode(body)
        if (
            model != natural_adapters.REVIEWER_MODEL_ID
            or request.get("schema") != timeline.REVIEW_REQUEST_SCHEMA
        ):
            raise AssertionError("脚本运输收到的 v31 复核请求不符")
        content = self._fixture.review(request)
        return self._response(
            body=body,
            model_id=natural_adapters.REVIEWER_MODEL_ID,
            content=content,
            completion_tokens=150,
        )


def _new_clients(
    plan: dict[str, Any],
    generation_ledger: Path,
    reviewer_ledger: Path,
    *,
    authorization: str | None,
    credential_loader: Callable[[], str] | None,
    generator_transport: Any,
    reviewer_transport: Any,
    budget_reader: Callable[[Path], dict[str, Any]],
) -> tuple[Any, Any]:
    generator = (
        natural_adapters.DeepSeekMultiTrajectoryUtteranceGeneratorClient(
            generation_ledger,
            authorization=authorization,
            max_calls=plan["generator"]["max_calls"],
            run_cap=Decimal(plan["generator"]["run_cap_cny"]),
            credential_loader=credential_loader,
            transport=generator_transport,
            budget_reader=budget_reader,
        )
    )
    reviewer = (
        natural_adapters.DeepSeekMultiTrajectoryUtteranceReviewerClient(
            reviewer_ledger,
            authorization=authorization,
            max_calls=plan["reviewer"]["max_calls"],
            run_cap=Decimal(plan["reviewer"]["run_cap_cny"]),
            credential_loader=credential_loader,
            transport=reviewer_transport,
            budget_reader=budget_reader,
        )
    )
    return generator, reviewer


def _evidence_paths(root: Path) -> list[Path]:
    return [Path(root) / name for name in EVIDENCE_FILE_NAMES]


def _init_evidence_vaults(
    root: Path,
    *,
    cipher: Any,
    run_id: str,
    freeze_sha256: str,
) -> tuple[list[EvidenceVault], list[dict[str, Any]]]:
    vaults: list[EvidenceVault] = []
    payloads: list[dict[str, Any]] = []
    for path in _evidence_paths(root):
        vault = EvidenceVault(path, cipher=cipher)
        payload = empty_evidence_payload(run_id, freeze_sha256)
        vault.save(payload)
        vaults.append(vault)
        payloads.append(payload)
    return vaults, payloads


def _reload_evidence(
    root: Path,
    *,
    cipher: Any,
    freeze_sha256: str,
) -> list[dict[str, Any]]:
    reloaded: list[dict[str, Any]] = []
    for path in _evidence_paths(root):
        vault = EvidenceVault(path, cipher=cipher)
        payload = vault.load()
        if payload["freeze_sha256"] != freeze_sha256:
            raise EvidenceVaultError(
                "v31 证据库冻结摘要不匹配",
                code="EVIDENCE_FREEZE_MISMATCH",
            )
        reloaded.append(payload)
    return reloaded


def _evidence_summary(
    root: Path,
    payloads: list[dict[str, Any]],
    *,
    cipher_label: str,
) -> dict[str, Any]:
    batches: list[dict[str, Any]] = []
    for path, payload in zip(_evidence_paths(root), payloads):
        batches.append(
            {
                "file_name": path.name,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "record_count": len(payload["cases"]),
            }
        )
    cases = [case for payload in payloads for case in payload["cases"]]
    return {
        "schema": VAULT_SCHEMA,
        "storage_format_reused_from": "v24",
        "batch_count": len(payloads),
        "max_cases_per_batch": EVIDENCE_BATCH_SIZE,
        "record_count": len(cases),
        "candidate_raw_captured": sum(
            case["generated"]["raw"] is not None for case in cases
        ),
        "review_raw_captured": sum(
            case["reviewed"]["raw"] is not None for case in cases
        ),
        "cipher": cipher_label,
        "plaintext_exported": False,
        "host_suffix_appended": False,
        "batches": batches,
    }


def _run_cases(
    cases: list[dict[str, Any]],
    generator: Any,
    reviewer: Any,
    vaults: list[EvidenceVault],
    payloads: list[dict[str, Any]],
    *,
    on_checkpoint: (
        Callable[[list[dict[str, Any]], list[dict[str, Any]]], None] | None
    ) = None,
) -> tuple[list[dict[str, Any]], str]:
    rows: list[dict[str, Any]] = []
    fatal_code = ""
    for sequence, case in enumerate(cases, start=1):
        batch_index = (sequence - 1) // EVIDENCE_BATCH_SIZE
        batch_sequence = (sequence - 1) % EVIDENCE_BATCH_SIZE + 1
        row, evidence = trajectory_execution.execute_captured_dialogue_action(
            deepcopy(case["action"]),
            generator,
            reviewer,
            sequence=batch_sequence,
            case_id=case["case_id"],
        )
        row["representative_trajectory"] = case["representative_trajectory"]
        row["occurrence_count"] = len(case["occurrences"])
        row["occurrences"] = deepcopy(case["occurrences"])
        rows.append(row)
        payloads[batch_index]["cases"].append(evidence)
        payloads[batch_index]["updated_at"] = utc_now()
        vaults[batch_index].save(payloads[batch_index])
        if on_checkpoint is not None:
            on_checkpoint(rows, payloads)
        if row["result_code"] in FATAL_RESULT_CODES:
            fatal_code = row["result_code"]
            break
    return rows, fatal_code


class _AuditedReplayGenerator:
    provider_id = "v31-audited-case-replay-generator"
    model_id = natural_adapters.GENERATOR_MODEL_ID

    def __init__(
        self,
        cases_by_frame: dict[str, dict[str, Any]],
        frozen_cases: list[dict[str, Any]],
    ) -> None:
        self._cases = cases_by_frame
        self._actions_by_frame = {
            item["frame_digest"]: item["action"] for item in frozen_cases
        }
        self._generation_calls = 0
        self._external_model_calls = 0

    def snapshot(self) -> dict[str, int]:
        return {
            "generation_calls": self._generation_calls,
            "external_model_calls": self._external_model_calls,
        }

    def generate(self, request: dict[str, Any]) -> str:
        digest = request["utterance_frame"]["frame_digest"]
        case = self._cases.get(digest)
        if case is None:
            raise RuntimeError("没有可重放的已审台词帧")
        expected = timeline.canonical_sha256(
            timeline.generation_request(self._actions_by_frame[digest])
        )
        if timeline.canonical_sha256(request) != expected:
            raise RuntimeError("重放生成请求与冻结不一致")
        raw = case["generated"]["raw"]
        if not isinstance(raw, str):
            raise RuntimeError("重放生成原文不可用")
        self._generation_calls += 1
        return raw


class _AuditedReplayReviewer:
    reviewer_id = "v31-audited-case-replay-reviewer"
    model_id = natural_adapters.REVIEWER_MODEL_ID

    def __init__(self, cases_by_frame: dict[str, dict[str, Any]]) -> None:
        self._cases = cases_by_frame
        self._review_calls = 0
        self._external_model_calls = 0

    def snapshot(self) -> dict[str, int]:
        return {
            "review_calls": self._review_calls,
            "external_model_calls": self._external_model_calls,
        }

    def review(self, request: dict[str, Any]) -> str:
        digest = request["utterance_frame"]["frame_digest"]
        case = self._cases.get(digest)
        if case is None:
            raise RuntimeError("没有可重放的已核复核帧")
        if request["candidate"]["candidate_digest"] != case["candidate_digest"]:
            raise RuntimeError("重放复核候选摘要与冻结不一致")
        raw = case["reviewed"]["raw"]
        if not isinstance(raw, str):
            raise RuntimeError("重放复核原文不可用")
        self._review_calls += 1
        return raw


def _assemble_from_evidence(
    record: dict[str, Any],
    trajectories: list[dict[str, Any]],
    payloads: list[dict[str, Any]],
) -> dict[str, Any]:
    evidence_cases = [case for payload in payloads for case in payload["cases"]]
    frozen_cases = record["dialogue_cases"]
    if len(evidence_cases) != len(frozen_cases) or not all(
        case["accepted"] for case in evidence_cases
    ):
        raise DevelopmentError(
            "只有全部独立案例已接纳后才能组装轨迹",
            code="TRAJECTORY_ASSEMBLY_INCOMPLETE",
        )
    cases_by_frame: dict[str, dict[str, Any]] = {}
    for case_index, (frozen, evidence) in enumerate(
        zip(frozen_cases, evidence_cases)
    ):
        if (
            evidence["case_id"] != frozen["case_id"]
            or evidence["sequence"] != case_index % EVIDENCE_BATCH_SIZE + 1
            or evidence["frame_digest"] != frozen["frame_digest"]
        ):
            raise DevelopmentError(
                "证据案例顺序、编号或台词帧与冻结不一致",
                code="TRAJECTORY_ASSEMBLY_INVALID",
            )
        cases_by_frame[frozen["frame_digest"]] = evidence
    replay_generator = _AuditedReplayGenerator(cases_by_frame, frozen_cases)
    replay_reviewer = _AuditedReplayReviewer(cases_by_frame)
    assembled: list[dict[str, Any]] = []
    dialogue_positions = 0
    for trajectory in trajectories:
        presented = timeline.present_timeline(
            deepcopy(trajectory["source_run"]),
            replay_generator,
            replay_reviewer,
        )
        timeline.verify_natural_timeline_trace(presented)
        summary = v30_runtime.summarize_presented_run(presented)
        entries = {
            entry["action_id"]: entry
            for entry in presented["natural_timeline_entries"]
        }
        rendered_rows: list[dict[str, str]] = []
        verified_bubbles = 0
        for node in trajectory["source_run"]["nodes"]:
            for action in node.get("actions", []):
                contract = action.get("structured_action", {})
                if timeline.presentation_mode(contract.get("action_type")) != "dialogue":
                    continue
                frame = timeline.seal_utterance_frame(action)
                evidence = cases_by_frame[frame["frame_digest"]]
                entry = entries.get(action["id"])
                if (
                    entry is None
                    or entry.get("mode") != "dialogue"
                    or entry.get("bubble_text") != evidence["candidate_text"]
                ):
                    raise DevelopmentError(
                        "组装气泡与已接纳候选不一致",
                        code="TRAJECTORY_ASSEMBLY_INVALID",
                    )
                verified_bubbles += 1
                dialogue_positions += 1
                rendered_rows.append(
                    {
                        "action_id": action["id"],
                        "text": entry["bubble_text"],
                    }
                )
        if verified_bubbles != summary["bubbles"]:
            raise DevelopmentError(
                "组装气泡数与呈现摘要不一致",
                code="TRAJECTORY_ASSEMBLY_INVALID",
            )
        assembled.append(
            {
                "trajectory": trajectory["key"],
                "run_id": trajectory["run_id"],
                "summary": summary,
                "verified_bubbles": verified_bubbles,
                "complete_time_labels": all(
                    entry["time_label"].strip()
                    for entry in presented["natural_timeline_entries"]
                ),
                "rendered_bubble_text_sha256": timeline.canonical_sha256(
                    rendered_rows
                ),
            }
        )
    gen_snapshot = replay_generator.snapshot()
    rev_snapshot = replay_reviewer.snapshot()
    if (
        gen_snapshot["generation_calls"] != dialogue_positions
        or rev_snapshot["review_calls"] != dialogue_positions
        or gen_snapshot["external_model_calls"] != 0
        or rev_snapshot["external_model_calls"] != 0
    ):
        raise DevelopmentError(
            "审后重放计数不一致",
            code="TRAJECTORY_REPLAY_ACCOUNTING_INVALID",
        )
    return {
        "assembled_trajectories": assembled,
        "dialogue_positions_verified": dialogue_positions,
        "unique_cases_reused": len(cases_by_frame),
        "replayed_generation_calls_without_network": gen_snapshot[
            "generation_calls"
        ],
        "replayed_review_calls_without_network": rev_snapshot["review_calls"],
        "replay_external_model_calls": 0,
        "public_report_contains_candidate_text": False,
    }


def run_offline(record: dict[str, Any] | None = None) -> dict[str, Any]:
    frozen = create_freeze() if record is None else record
    verify_freeze(frozen)
    analysis = _analyse()
    cases = deepcopy(frozen["dialogue_cases"])
    trajectories = analysis["trajectories"]
    plan = frozen["plan"]
    generation_transport = ScriptedGeneratorTransport()
    reviewer_transport = ScriptedReviewerTransport()
    with tempfile.TemporaryDirectory(prefix="dorm-v31-offline-") as temporary:
        root = Path(temporary)
        generation_ledger, reviewer_ledger = default_ledger_paths(root)
        cipher = ProcessLocalRehearsalCipher()
        run_id = new_run_id()
        vaults, payloads = _init_evidence_vaults(
            root,
            cipher=cipher,
            run_id=run_id,
            freeze_sha256=frozen["freeze_sha256"],
        )
        generator, reviewer = _new_clients(
            plan,
            generation_ledger,
            reviewer_ledger,
            authorization=AUTHORIZATION,
            credential_loader=lambda: OFFLINE_SYNTHETIC_KEY,
            generator_transport=generation_transport,
            reviewer_transport=reviewer_transport,
            budget_reader=lambda _root: {"remaining_cny": "100"},
        )
        rows, fatal_code = _run_cases(
            cases,
            generator,
            reviewer,
            vaults,
            payloads,
        )
        reloaded = _reload_evidence(
            root,
            cipher=cipher,
            freeze_sha256=frozen["freeze_sha256"],
        )
        evidence = _evidence_summary(
            root,
            reloaded,
            cipher_label="process_local_rehearsal_not_cryptography",
        )
        evidence["reloaded_verified"] = True
        generation_audits = generator.audits
        reviewer_audits = reviewer.audits
        generation_summary = generator.ledger.summary()
        reviewer_summary = reviewer.ledger.summary()
        reported_external = (
            generator.external_model_calls
            + reviewer.external_model_calls
        )
        assembly = (
            _assemble_from_evidence(frozen, trajectories, reloaded)
            if not fatal_code
            and len(rows) == len(cases)
            and all(row["accepted"] for row in rows)
            else None
        )
    accepted = sum(bool(row["accepted"]) for row in rows)
    report: dict[str, Any] = {
        "format": OFFLINE_FORMAT,
        "mode": "offline_scripted_transport_with_temporary_evidence_batches",
        "status": "stopped" if fatal_code else "completed",
        "fatal_code": fatal_code,
        "offline": True,
        "real_profile_or_key_access": False,
        "real_network_calls": 0,
        "freeze_sha256": frozen["freeze_sha256"],
        "boundary": boundary_metadata(),
        "plan": plan,
        "scripted_generation_transport_posts": generation_transport.posts,
        "scripted_reviewer_transport_posts": reviewer_transport.posts,
        "scripted_external_model_calls_reported": reported_external,
        "accepted": accepted,
        "rejected": len(rows) - accepted,
        "processed": len(rows),
        "total": len(cases),
        "rows": rows,
        "generator_audits": generation_audits,
        "reviewer_audits": reviewer_audits,
        "generator_ledger": generation_summary,
        "reviewer_ledger": reviewer_summary,
        "evidence": evidence,
        "evidence_vaults_are_temporary_and_deleted": True,
        "same_flash_model_two_call_review": True,
        "review_model_independence": False,
        "automatic_scripted_acceptance_is_not_semantic_quality": True,
        "public_report_contains_candidate_text": False,
    }
    if assembly is not None:
        report.update(assembly)
        report["trajectory_assembly_complete"] = True
    else:
        report["trajectory_assembly_complete"] = False
    return report


def execute_live(
    run_dir: Path,
    *,
    authorization: str | None,
    use_saved_key: bool = False,
    credential_loader: Callable[[], str] | None = None,
    generator_transport: Any = None,
    reviewer_transport: Any = None,
    budget_reader: Callable[[Path], dict[str, Any]] = budget_inventory,
    generation_ledger_path: Path | None = None,
    reviewer_ledger_path: Path | None = None,
    freeze_path: Path = FREEZE_PATH,
    cipher: Any = None,
) -> dict[str, Any]:
    if authorization != AUTHORIZATION:
        raise DevelopmentError(
            "v31 多轨迹表达调用尚未得到精确授权",
            code="AUTHORIZATION_REQUIRED",
        )
    if credential_loader is None and not use_saved_key:
        raise DevelopmentError(
            "live 必须显式选择保存的 DPAPI 凭据或注入测试读取器",
            code="CREDENTIAL_SOURCE_REQUIRED",
        )
    run_dir = Path(run_dir).expanduser().resolve()
    if run_dir.exists():
        raise FileExistsError("v31 运行目录已存在，不覆盖、不重跑")

    record = load_freeze(freeze_path)
    if record["plan"] != development_plan():
        raise DevelopmentError("v31 计划与冻结不一致", code="FREEZE_DRIFT")
    analysis = _analyse()
    cases = deepcopy(record["dialogue_cases"])
    trajectories = analysis["trajectories"]
    plan = record["plan"]

    if generation_ledger_path is None or reviewer_ledger_path is None:
        default_generation, default_reviewer = default_ledger_paths()
        generation_ledger_path = Path(
            generation_ledger_path or default_generation
        )
        reviewer_ledger_path = Path(
            reviewer_ledger_path or default_reviewer
        )
    generation_ledger_path = Path(generation_ledger_path)
    reviewer_ledger_path = Path(reviewer_ledger_path)
    if generation_ledger_path == reviewer_ledger_path:
        raise DevelopmentError(
            "v31 生成与复核必须使用独立费用台账",
            code="LEDGER_POLICY",
        )
    if generation_ledger_path.parent != reviewer_ledger_path.parent:
        raise DevelopmentError(
            "v31 双端口台账必须位于同一预算范围",
            code="LEDGER_POLICY",
        )
    if generation_ledger_path.exists() or reviewer_ledger_path.exists():
        raise FileExistsError("v31 台账已存在，不自动覆盖或重跑")
    ledger_root = generation_ledger_path.parent
    required = Decimal(plan["combined_conservative_reservation_cny"])
    if required > MAX_RUN_CAP_CNY:
        raise DevelopmentError("v31 计划超过本轮上限", code="BUDGET_LIMIT")
    try:
        inventory = budget_reader(ledger_root)
        remaining = Decimal(inventory["remaining_cny"])
    except Exception:
        raise DevelopmentError(
            "v31 累计预算状态无效",
            code="BUDGET_LIMIT",
        ) from None
    if not remaining.is_finite() or remaining < required:
        raise DevelopmentError("v31 累计预算不足", code="BUDGET_LIMIT")

    run_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    report_path = run_dir / "live-report-v1.json"
    run_id = new_run_id()
    cipher_label = (
        "windows_dpapi_current_user"
        if cipher is None
        else "injected_test_cipher"
    )
    vaults, payloads = _init_evidence_vaults(
        run_dir,
        cipher=cipher,
        run_id=run_id,
        freeze_sha256=record["freeze_sha256"],
    )
    report: dict[str, Any] = {
        "format": REPORT_FORMAT,
        "mode": "controlled_v31_multitimed_bubbles",
        "status": "prepared",
        "offline": False,
        "run_id": run_id,
        "real_profile_access": False,
        "formal_holdout": False,
        "boundary": boundary_metadata(),
        "plan": plan,
        "freeze_sha256": record["freeze_sha256"],
        "budget_before": inventory,
        "credential_sources": {
            "generator": "not_loaded",
            "reviewer": "not_loaded",
        },
        "same_flash_model_two_call_review": True,
        "review_model_independence": False,
        "public_report_contains_candidate_text": False,
        "evidence": _evidence_summary(
            run_dir,
            payloads,
            cipher_label=cipher_label,
        ),
    }
    report["evidence"]["reloaded_verified"] = False
    write_new(report_path, report)

    generator: Any = None
    reviewer: Any = None
    rows: list[dict[str, Any]] = []
    fatal_code = ""
    try:
        generator, reviewer = _new_clients(
            plan,
            generation_ledger_path,
            reviewer_ledger_path,
            authorization=authorization,
            credential_loader=credential_loader,
            generator_transport=generator_transport,
            reviewer_transport=reviewer_transport,
            budget_reader=budget_reader,
        )

        def on_case(
            partial_rows: list[dict[str, Any]],
            current_payloads: list[dict[str, Any]],
        ) -> None:
            report["rows"] = deepcopy(partial_rows)
            report["processed"] = len(partial_rows)
            report["evidence"] = _evidence_summary(
                run_dir,
                current_payloads,
                cipher_label=cipher_label,
            )
            report["evidence"]["reloaded_verified"] = False
            checkpoint(report_path, report)

        rows, fatal_code = _run_cases(
            cases,
            generator,
            reviewer,
            vaults,
            payloads,
            on_checkpoint=on_case,
        )
        report.update(
            {
                "status": "stopped" if fatal_code else "completed",
                "fatal_code": fatal_code,
                "accepted": sum(bool(row["accepted"]) for row in rows),
                "rejected": sum(not row["accepted"] for row in rows),
                "processed": len(rows),
                "total": len(cases),
                "rows": rows,
            }
        )
    except KeyboardInterrupt:
        report.update(
            status="stopped",
            fatal_code="INTERRUPTED",
            rows=rows,
            processed=len(rows),
            total=len(cases),
        )
    except Exception as error:
        report.update(
            status="stopped",
            fatal_code=str(
                getattr(error, "code", "MULTITIMED_DEVELOPMENT_FAILED")
            ),
            rows=rows,
            processed=len(rows),
            total=len(cases),
        )

    if generator is not None:
        report["credential_sources"]["generator"] = generator.credential_source
        report["generator_transport_attempts"] = generator.external_model_calls
        report["generator_audits"] = generator.audits
        report["generator_ledger"] = generator.ledger.summary()
    if reviewer is not None:
        report["credential_sources"]["reviewer"] = reviewer.credential_source
        report["reviewer_transport_attempts"] = reviewer.external_model_calls
        report["reviewer_audits"] = reviewer.audits
        report["reviewer_ledger"] = reviewer.ledger.summary()
    report["external_model_calls_reported"] = (
        getattr(generator, "external_model_calls", 0)
        + getattr(reviewer, "external_model_calls", 0)
    )
    try:
        reloaded = _reload_evidence(
            run_dir,
            cipher=cipher,
            freeze_sha256=record["freeze_sha256"],
        )
        report["evidence"] = _evidence_summary(
            run_dir,
            reloaded,
            cipher_label=cipher_label,
        )
        report["evidence"]["reloaded_verified"] = True
        if (
            not fatal_code
            and len(rows) == len(cases)
            and all(row["accepted"] for row in rows)
        ):
            report.update(
                _assemble_from_evidence(record, trajectories, reloaded)
            )
            report["trajectory_assembly_complete"] = True
        else:
            report["trajectory_assembly_complete"] = False
    except Exception as error:
        report["trajectory_assembly_complete"] = False
        report["status"] = "stopped"
        report["fatal_code"] = str(
            getattr(error, "code", "EVIDENCE_OR_ASSEMBLY_FAILED")
        )
    try:
        report["budget_after"] = budget_reader(ledger_root)
    except Exception:
        report["budget_after"] = {"status": "unverified"}
    report["updated_at"] = utc_now()
    checkpoint(report_path, report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v31 多轨迹自然气泡冻结与受控开发运行器"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("plan")
    freeze_command = commands.add_parser("freeze")
    freeze_command.add_argument("--output", type=Path, default=FREEZE_PATH)
    offline_command = commands.add_parser("offline")
    offline_command.add_argument("--freeze", type=Path, default=FREEZE_PATH)
    offline_command.add_argument("--output", type=Path)
    live_command = commands.add_parser("live")
    live_command.add_argument("--freeze", type=Path, default=FREEZE_PATH)
    live_command.add_argument("--run-dir", type=Path, required=True)
    live_command.add_argument("--authorization")
    live_command.add_argument("--use-saved-key", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            print(
                json.dumps(
                    development_plan(),
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
        if args.command == "freeze":
            write_new(args.output, create_freeze())
            print(f"v31 冻结完成：{args.output}")
            return 0
        if args.command == "offline":
            report = run_offline(load_freeze(args.freeze))
            if args.output is not None:
                write_new(args.output, report)
                print(f"v31 离线多轨迹表达演练：{args.output}")
            else:
                print(
                    json.dumps(
                        {
                            "status": report["status"],
                            "accepted": report["accepted"],
                            "total": report["total"],
                            "unique_dialogue_cases": report["plan"][
                                "unique_dialogue_cases"
                            ],
                        },
                        ensure_ascii=False,
                    )
                )
            return 0 if report["status"] == "completed" else 1
        if args.command == "live":
            report = execute_live(
                args.run_dir,
                authorization=args.authorization,
                use_saved_key=args.use_saved_key,
                freeze_path=args.freeze,
            )
            print(
                json.dumps(
                    {
                        "status": report["status"],
                        "fatal_code": report.get("fatal_code", ""),
                        "accepted": report.get("accepted", 0),
                        "total": report.get("total", 0),
                        "trajectory_assembly_complete": report.get(
                            "trajectory_assembly_complete", False
                        ),
                    },
                    ensure_ascii=False,
                )
            )
            return 0 if report["status"] == "completed" else 1
    except (DevelopmentError, FileExistsError) as error:
        code = getattr(error, "code", "OUTPUT_EXISTS")
        print(f"v31 停止：{code}：{error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
