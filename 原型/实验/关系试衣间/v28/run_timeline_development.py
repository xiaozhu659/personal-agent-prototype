"""Plan, freeze, rehearse and separately authorize v28 timeline bubbles.

No command performs a real network call without explicit owner authorization.
The live path requires the exact v28 marker, saved-key or injected credentials,
an untouched freeze, unused v28 ledgers, a new run directory and sufficient
conservative cumulative budget.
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
OPEN_SOURCE_V22 = HERE.parents[1] / "开源分身" / "v22"
for directory in (
    PROTOTYPE,
    V24_ROOT,
    V20_ROOT,
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import engine as v20_engine  # noqa: E402
import natural_adapters  # noqa: E402
import timeline_presentation as timeline  # noqa: E402
from evidence_vault import (  # noqa: E402
    EvidenceVault,
    EvidenceVaultError,
    VAULT_FILE_NAME,
    VAULT_SCHEMA,
    empty_evidence_payload,
    new_run_id,
    utc_now,
)
from offline_fixture_ports import (  # noqa: E402
    OfflineAtomEchoUtteranceGenerator,
    OfflineFaithfulUtteranceReviewer,
)
from timeline_execution import execute_captured_dialogue_action  # noqa: E402

# Importing the adapters above installs the shared budget reader's module path.
from fidelity_adapters import budget_inventory  # noqa: E402


AUTHORIZATION = natural_adapters.AUTHORIZATION
ARTIFACTS = HERE / "artifacts"
FREEZE_PATH = ARTIFACTS / "development-freeze-v1.json"
OFFLINE_PATH = ARTIFACTS / "offline-development-rehearsal-v1.json"
FREEZE_FORMAT = "relationship-fitting-room-v28-timeline-bubble-freeze-v1"
PLAN_FORMAT = "relationship-fitting-room-v28-timeline-bubble-plan-v1"
OFFLINE_FORMAT = "relationship-fitting-room-v28-offline-timeline-rehearsal-v1"
REPORT_FORMAT = "relationship-fitting-room-v28-timeline-bubble-report-v1"
ROOT_RUN_ID = "v28-frozen-default-root"
MAX_RUN_CAP_CNY = Decimal("3.00")
OFFLINE_SYNTHETIC_KEY = "sk-v28-offline-fixture-00000001"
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
        "presentation_contract_version": "v28",
        "source_decision_owner": "v20_structured_action",
        "user_visible_source": "actions[].natural_presentation",
        "dialogue_channel": "reviewed_natural_speech_bubble",
        "host_record_channel": "fixed_mechanism_intent",
        "generation_exposes_private_reason": False,
        "generation_exposes_host_labels_or_scope": False,
        "host_records_never_call_models": True,
        "labels_source": "host_structured_decision_only",
        "model_text_used_to_choose_labels": False,
        "boundary_note_in_speech_bubble": False,
        "legacy_v20_public_text_used_as_bubble": False,
        "same_flash_model_two_call_review": True,
        "review_model_independence": False,
    }


def _source_trace_sha256(run: dict[str, Any]) -> str:
    body = {key: value for key, value in run.items() if key != "trace_sha256"}
    encoded = json.dumps(
        body,
        ensure_ascii=False,
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _source_run() -> dict[str, Any]:
    run = deepcopy(v20_engine.run_autonomous(ROOT_RUN_ID).run)
    if (
        run.get("schema") != timeline.SOURCE_SCHEMA
        or run.get("run_id") != ROOT_RUN_ID
        or run.get("trace_sha256") != _source_trace_sha256(run)
    ):
        raise DevelopmentError(
            "v28 默认根运行或摘要无效",
            code="SOURCE_RUN_INVALID",
        )
    return run


def _source_actions(
    run: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    dialogue: list[dict[str, Any]] = []
    host_records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for node in run.get("nodes", []):
        for action in node.get("actions", []):
            action_id = action.get("id")
            if not isinstance(action_id, str) or action_id in seen:
                raise DevelopmentError(
                    "源运行行动编号无效或重复",
                    code="SOURCE_INVENTORY_INVALID",
                )
            seen.add(action_id)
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
            if mode == "dialogue":
                try:
                    timeline.seal_utterance_frame(action)
                except timeline.TimelinePresentationError:
                    raise DevelopmentError(
                        "源运行对话行动不能封存台词帧",
                        code="SOURCE_INVENTORY_INVALID",
                    ) from None
                dialogue.append(deepcopy(action))
            else:
                host_records.append(deepcopy(action))
    if len(dialogue) != 7 or len(host_records) != 13:
        raise DevelopmentError(
            "v28 默认根必须保持 7 个对话气泡和 13 条主机记录",
            code="SOURCE_INVENTORY_INVALID",
        )
    return dialogue, host_records


def _action_inventory(
    dialogue: list[dict[str, Any]],
    host_records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for mode, actions in (("dialogue", dialogue), ("host_record", host_records)):
        for action in actions:
            contract = action["structured_action"]
            row = {
                "action_id": action["id"],
                "actor_id": action["actor_id"],
                "action_type": contract["action_type"],
                "mode": mode,
                "action_digest": timeline.canonical_sha256(action),
            }
            if mode == "dialogue":
                row["frame_digest"] = timeline.seal_utterance_frame(action)[
                    "frame_digest"
                ]
            rows.append(row)
    return sorted(rows, key=lambda row: row["action_id"])


def _reviewer_upper_bound_request(
    action: dict[str, Any],
) -> dict[str, Any]:
    placeholder = "测" * 300
    bundle = timeline.TimelineUtteranceBundle(
        frame=timeline.seal_utterance_frame(action),
        candidate_text=placeholder,
        candidate_digest="f" * 64,
        rendered_text=placeholder,
    )
    return timeline.review_request(action, bundle)


def development_plan(
    run: dict[str, Any] | None = None,
) -> dict[str, Any]:
    selected_run = _source_run() if run is None else run
    dialogue, host_records = _source_actions(selected_run)
    rows: list[dict[str, Any]] = []
    generation_total = Decimal("0")
    review_upper_total = Decimal("0")
    for action in dialogue:
        generation_body = natural_adapters.generator_request_body(
            timeline.generation_request(action)
        )
        generation_held = natural_adapters.generator_reservation(
            len(generation_body)
        )
        review_body = natural_adapters.reviewer_request_body(
            _reviewer_upper_bound_request(action)
        )
        review_held = natural_adapters.reviewer_reservation(len(review_body))
        generation_total += generation_held
        review_upper_total += review_held
        frame = timeline.seal_utterance_frame(action)
        rows.append(
            {
                "action_id": action["id"],
                "actor_id": action["actor_id"],
                "action_type": action["structured_action"]["action_type"],
                "action_digest": timeline.canonical_sha256(action),
                "frame_digest": frame["frame_digest"],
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
        )
    combined = generation_total + review_upper_total
    if (
        generation_total > natural_adapters.MAX_PORT_RUN_CAP_CNY
        or review_upper_total > natural_adapters.MAX_PORT_RUN_CAP_CNY
        or combined > MAX_RUN_CAP_CNY
    ):
        raise DevelopmentError(
            "v28 计划超过保守预算硬上限",
            code="BUDGET_LIMIT",
        )
    return {
        "format": PLAN_FORMAT,
        "catalog_id": "v28-default-root-dialogue-bubbles",
        "root_run_id": selected_run["run_id"],
        "source_trace_sha256": selected_run["trace_sha256"],
        "source_action_count": len(dialogue) + len(host_records),
        "source_by_mode": {
            "dialogue": len(dialogue),
            "host_record": len(host_records),
        },
        "action_inventory": _action_inventory(dialogue, host_records),
        "boundary": boundary_metadata(),
        "generator": {
            "provider_id": natural_adapters.GENERATOR_PROVIDER_ID,
            "model_id": natural_adapters.GENERATOR_MODEL_ID,
            "max_calls": len(rows),
            "max_output_tokens_per_request": (
                natural_adapters.GENERATOR_MAX_OUTPUT_TOKENS
            ),
            "conservative_reservation_cny": str(generation_total),
            "run_cap_cny": str(generation_total),
        },
        "reviewer": {
            "reviewer_id": natural_adapters.REVIEWER_ID,
            "model_id": natural_adapters.REVIEWER_MODEL_ID,
            "max_calls": len(rows),
            "max_output_tokens_per_request": (
                natural_adapters.REVIEWER_MAX_OUTPUT_TOKENS
            ),
            "conservative_reservation_cny": str(review_upper_total),
            "run_cap_cny": str(review_upper_total),
            "planning_basis": "worst_case_300_character_timeline_bubble",
        },
        "max_external_model_calls": len(rows) * 2,
        "combined_conservative_reservation_cny": str(combined),
        "combined_run_cap_cny": str(MAX_RUN_CAP_CNY),
        "actions": rows,
    }


def source_hashes() -> dict[str, str]:
    paths = [
        HERE / "timeline_presentation.py",
        HERE / "offline_fixture_ports.py",
        HERE / "natural_adapters.py",
        HERE / "timeline_execution.py",
        HERE / "run_timeline_development.py",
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
        raise FileNotFoundError("v28 绑定源码缺失：" + ", ".join(missing))
    return {
        str(path.relative_to(PROJECT)).replace("\\", "/"): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in sorted(paths)
    }


def create_freeze() -> dict[str, Any]:
    run = _source_run()
    dialogue, host_records = _source_actions(run)
    plan = development_plan(run)
    record: dict[str, Any] = {
        "format": FREEZE_FORMAT,
        "catalog_id": "v28-default-root-dialogue-bubbles",
        "fresh_development_only": True,
        "real_profile_or_key_access": False,
        "formal_holdout": False,
        "authorization_marker": AUTHORIZATION,
        "live_requires_separate_authorization": True,
        "real_model_calls_executed": 0,
        "evidence_vault_schema": VAULT_SCHEMA,
        "root_run_id": ROOT_RUN_ID,
        "source_trace_sha256": run["trace_sha256"],
        "source_schema": run["schema"],
        "source_action_count": len(dialogue) + len(host_records),
        "source_by_mode": {
            "dialogue": len(dialogue),
            "host_record": len(host_records),
        },
        "host_record_action_ids": [action["id"] for action in host_records],
        "boundary": boundary_metadata(),
        "dialogue_actions": dialogue,
        "dialogue_actions_sha256": timeline.canonical_sha256(dialogue),
        "plan": plan,
        "source_hashes": source_hashes(),
    }
    record["freeze_sha256"] = timeline.canonical_sha256(record)
    return record


def verify_freeze(record: object) -> list[dict[str, Any]]:
    expected_keys = {
        "format",
        "catalog_id",
        "fresh_development_only",
        "real_profile_or_key_access",
        "formal_holdout",
        "authorization_marker",
        "live_requires_separate_authorization",
        "real_model_calls_executed",
        "evidence_vault_schema",
        "root_run_id",
        "source_trace_sha256",
        "source_schema",
        "source_action_count",
        "source_by_mode",
        "host_record_action_ids",
        "boundary",
        "dialogue_actions",
        "dialogue_actions_sha256",
        "plan",
        "source_hashes",
        "freeze_sha256",
    }
    if not isinstance(record, dict) or set(record) != expected_keys:
        raise DevelopmentError("v28 冻结结构无效", code="FREEZE_INVALID")
    body = {
        key: value for key, value in record.items() if key != "freeze_sha256"
    }
    if record["freeze_sha256"] != timeline.canonical_sha256(body):
        raise DevelopmentError("v28 冻结摘要不一致", code="FREEZE_TAMPERED")
    run = _source_run()
    dialogue, host_records = _source_actions(run)
    plan = development_plan(run)
    if (
        record["format"] != FREEZE_FORMAT
        or record["catalog_id"] != plan["catalog_id"]
        or record["fresh_development_only"] is not True
        or record["real_profile_or_key_access"] is not False
        or record["formal_holdout"] is not False
        or record["authorization_marker"] != AUTHORIZATION
        or record["live_requires_separate_authorization"] is not True
        or record["real_model_calls_executed"] != 0
        or record["evidence_vault_schema"] != VAULT_SCHEMA
        or record["root_run_id"] != ROOT_RUN_ID
        or record["source_trace_sha256"] != run["trace_sha256"]
        or record["source_schema"] != run["schema"]
        or record["source_action_count"] != len(dialogue) + len(host_records)
        or record["source_by_mode"] != {
            "dialogue": len(dialogue),
            "host_record": len(host_records),
        }
        or record["host_record_action_ids"]
        != [action["id"] for action in host_records]
        or record["boundary"] != boundary_metadata()
        or record["dialogue_actions"] != dialogue
        or record["dialogue_actions_sha256"] != timeline.canonical_sha256(dialogue)
        or record["plan"] != plan
        or record["source_hashes"] != source_hashes()
    ):
        raise DevelopmentError(
            "v28 冻结内容、根运行或源码已漂移",
            code="FREEZE_DRIFT",
        )
    return deepcopy(dialogue)


def load_freeze(path: Path = FREEZE_PATH) -> dict[str, Any]:
    try:
        record = json.loads(
            Path(path).read_text(encoding="utf-8"),
            object_pairs_hook=_unique_object,
        )
    except (OSError, ValueError, TypeError):
        raise DevelopmentError("v28 冻结无法读取", code="FREEZE_INVALID") from None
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
            "v28-process-local-rehearsal-not-cryptography-"
            + secrets.token_hex(16)
        ).encode("ascii")
        self._values[token] = bytes(plaintext)
        return token

    def unprotect(self, ciphertext: bytes, entropy: bytes) -> bytes:
        if ciphertext not in self._values:
            raise EvidenceVaultError(
                "离线演练密文不可读取",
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
                "system_fingerprint": "v28-offline-scripted-transport",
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
            raise AssertionError("脚本运输收到的 v28 生成请求不符")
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
            raise AssertionError("脚本运输收到的 v28 复核请求不符")
        content = self._fixture.review(request)
        return self._response(
            body=body,
            model_id=natural_adapters.REVIEWER_MODEL_ID,
            content=content,
            completion_tokens=150,
        )


def _evidence_summary(
    vault: EvidenceVault,
    payload: dict[str, Any],
    *,
    cipher_label: str,
) -> dict[str, Any]:
    return {
        "schema": payload["schema"],
        "run_id": payload["run_id"],
        "file_name": VAULT_FILE_NAME,
        "vault_sha256": vault.sha256(),
        "record_count": len(payload["cases"]),
        "candidate_raw_captured": sum(
            case["generated"]["raw"] is not None
            for case in payload["cases"]
        ),
        "review_raw_captured": sum(
            case["reviewed"]["raw"] is not None
            for case in payload["cases"]
        ),
        "cipher": cipher_label,
        "plaintext_exported": False,
        "storage_format_reused_from": "v24",
        "host_suffix_appended": False,
    }


def _run_clients(
    actions: list[dict[str, Any]],
    generator: Any,
    reviewer: Any,
    vault: EvidenceVault,
    payload: dict[str, Any],
    *,
    on_checkpoint: (
        Callable[[list[dict[str, Any]], dict[str, Any]], None] | None
    ) = None,
) -> tuple[list[dict[str, Any]], str]:
    rows: list[dict[str, Any]] = []
    fatal_code = ""
    for sequence, action in enumerate(actions, start=1):
        row, evidence = execute_captured_dialogue_action(
            action,
            generator,
            reviewer,
            sequence=sequence,
        )
        rows.append(row)
        payload["cases"].append(evidence)
        payload["updated_at"] = utc_now()
        vault.save(payload)
        if on_checkpoint is not None:
            on_checkpoint(rows, payload)
        if row["result_code"] in FATAL_RESULT_CODES:
            fatal_code = row["result_code"]
            break
    return rows, fatal_code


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
    generator = natural_adapters.DeepSeekTimelineUtteranceGeneratorClient(
        generation_ledger,
        authorization=authorization,
        max_calls=plan["generator"]["max_calls"],
        run_cap=Decimal(plan["generator"]["run_cap_cny"]),
        credential_loader=credential_loader,
        transport=generator_transport,
        budget_reader=budget_reader,
    )
    reviewer = natural_adapters.DeepSeekTimelineUtteranceReviewerClient(
        reviewer_ledger,
        authorization=authorization,
        max_calls=plan["reviewer"]["max_calls"],
        run_cap=Decimal(plan["reviewer"]["run_cap_cny"]),
        credential_loader=credential_loader,
        transport=reviewer_transport,
        budget_reader=budget_reader,
    )
    return generator, reviewer


def run_offline(record: dict[str, Any] | None = None) -> dict[str, Any]:
    frozen = create_freeze() if record is None else record
    verify_freeze(frozen)
    actions = deepcopy(frozen["dialogue_actions"])
    plan = frozen["plan"]
    generation_transport = ScriptedGeneratorTransport()
    reviewer_transport = ScriptedReviewerTransport()
    with tempfile.TemporaryDirectory(prefix="dorm-v28-offline-") as temporary:
        root = Path(temporary)
        generation_ledger, reviewer_ledger = default_ledger_paths(root)
        cipher = ProcessLocalRehearsalCipher()
        vault = EvidenceVault(root / VAULT_FILE_NAME, cipher=cipher)
        payload = empty_evidence_payload(
            new_run_id(),
            frozen["freeze_sha256"],
        )
        vault.save(payload)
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
        rows, fatal_code = _run_clients(
            actions,
            generator,
            reviewer,
            vault,
            payload,
        )
        reloaded = vault.load()
        evidence = _evidence_summary(
            vault,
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
    accepted = sum(bool(row["accepted"]) for row in rows)
    return {
        "format": OFFLINE_FORMAT,
        "mode": "offline_scripted_transport_with_temporary_evidence_vault",
        "status": "stopped" if fatal_code else "completed",
        "fatal_code": fatal_code,
        "offline": True,
        "real_profile_or_key_access": False,
        "real_network_calls": 0,
        "source_trace_sha256": frozen["source_trace_sha256"],
        "freeze_sha256": frozen["freeze_sha256"],
        "boundary": boundary_metadata(),
        "plan": plan,
        "host_records_not_executed": frozen["source_by_mode"]["host_record"],
        "scripted_generation_transport_posts": generation_transport.posts,
        "scripted_reviewer_transport_posts": reviewer_transport.posts,
        "scripted_external_model_calls_reported": reported_external,
        "accepted": accepted,
        "rejected": len(rows) - accepted,
        "processed": len(rows),
        "total": len(actions),
        "rows": rows,
        "generator_audits": generation_audits,
        "reviewer_audits": reviewer_audits,
        "generator_ledger": generation_summary,
        "reviewer_ledger": reviewer_summary,
        "evidence": evidence,
        "public_report_contains_candidate_text": False,
        "evidence_vault_is_temporary_and_deleted": True,
        "same_flash_model_two_call_review": True,
        "review_model_independence": False,
        "automatic_scripted_acceptance_is_not_semantic_quality": True,
    }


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
            "v28 时间线气泡开发调用尚未得到精确授权",
            code="AUTHORIZATION_REQUIRED",
        )
    if credential_loader is None and not use_saved_key:
        raise DevelopmentError(
            "live 必须显式选择保存的 DPAPI 凭据或注入测试读取器",
            code="CREDENTIAL_SOURCE_REQUIRED",
        )
    run_dir = Path(run_dir).expanduser().resolve()
    if run_dir.exists():
        raise FileExistsError("v28 运行目录已存在，不覆盖、不重跑")

    record = load_freeze(freeze_path)
    actions = deepcopy(record["dialogue_actions"])
    plan = record["plan"]
    if plan != development_plan():
        raise DevelopmentError("v28 计划与冻结不一致", code="FREEZE_DRIFT")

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
            "v28 生成与复核必须使用独立费用台账",
            code="LEDGER_POLICY",
        )
    if generation_ledger_path.parent != reviewer_ledger_path.parent:
        raise DevelopmentError(
            "v28 双端口台账必须位于同一预算范围",
            code="LEDGER_POLICY",
        )
    if generation_ledger_path.exists() or reviewer_ledger_path.exists():
        raise FileExistsError("v28 台账已存在，不自动覆盖或重跑")
    ledger_root = generation_ledger_path.parent
    required = Decimal(plan["combined_conservative_reservation_cny"])
    if required > MAX_RUN_CAP_CNY:
        raise DevelopmentError("v28 计划超过本轮上限", code="BUDGET_LIMIT")
    try:
        inventory = budget_reader(ledger_root)
        remaining = Decimal(inventory["remaining_cny"])
    except Exception:
        raise DevelopmentError(
            "v28 累计预算状态无效",
            code="BUDGET_LIMIT",
        ) from None
    if not remaining.is_finite() or remaining < required:
        raise DevelopmentError("v28 累计预算不足", code="BUDGET_LIMIT")

    run_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    report_path = run_dir / "live-report-v1.json"
    vault_path = run_dir / VAULT_FILE_NAME
    run_id = new_run_id()
    report: dict[str, Any] = {
        "format": REPORT_FORMAT,
        "mode": "controlled_v28_timeline_bubbles",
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
    }
    write_new(report_path, report)
    cipher_label = (
        "windows_dpapi_current_user"
        if cipher is None
        else "injected_test_cipher"
    )
    vault = EvidenceVault(vault_path, cipher=cipher)
    payload = empty_evidence_payload(run_id, record["freeze_sha256"])
    vault.save(payload)
    report["evidence"] = _evidence_summary(
        vault,
        payload,
        cipher_label=cipher_label,
    )
    report["evidence"]["reloaded_verified"] = False
    checkpoint(report_path, report)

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

        def on_action(
            partial_rows: list[dict[str, Any]],
            current_payload: dict[str, Any],
        ) -> None:
            report["rows"] = deepcopy(partial_rows)
            report["processed"] = len(partial_rows)
            report["evidence"] = _evidence_summary(
                vault,
                current_payload,
                cipher_label=cipher_label,
            )
            report["evidence"]["reloaded_verified"] = False
            checkpoint(report_path, report)

        rows, fatal_code = _run_clients(
            actions,
            generator,
            reviewer,
            vault,
            payload,
            on_checkpoint=on_action,
        )
        report.update(
            {
                "status": "stopped" if fatal_code else "completed",
                "fatal_code": fatal_code,
                "accepted": sum(bool(row["accepted"]) for row in rows),
                "rejected": sum(not row["accepted"] for row in rows),
                "processed": len(rows),
                "total": len(actions),
                "rows": rows,
                "timeline_complete": (
                    len(rows) == len(actions)
                    and all(bool(row["accepted"]) for row in rows)
                ),
            }
        )
    except KeyboardInterrupt:
        report.update(
            status="stopped",
            fatal_code="INTERRUPTED",
            rows=rows,
            processed=len(rows),
            total=len(actions),
            timeline_complete=False,
        )
    except Exception as error:
        report.update(
            status="stopped",
            fatal_code=str(
                getattr(error, "code", "TIMELINE_DEVELOPMENT_FAILED")
            ),
            rows=rows,
            processed=len(rows),
            total=len(actions),
            timeline_complete=False,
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
        final_payload = vault.load()
        report["evidence"] = _evidence_summary(
            vault,
            final_payload,
            cipher_label=cipher_label,
        )
        report["evidence"]["reloaded_verified"] = True
    except Exception as error:
        report["evidence"]["reloaded_verified"] = False
        report["status"] = "stopped"
        report["fatal_code"] = str(
            getattr(error, "code", "EVIDENCE_RELOAD_FAILED")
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
        description="v28 时间线自然气泡冻结与受控开发运行器"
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
            record = create_freeze()
            write_new(args.output, record)
            print(f"v28 冻结完成：{args.output}")
            return 0
        if args.command == "offline":
            record = load_freeze(args.freeze)
            report = run_offline(record)
            if args.output is not None:
                write_new(args.output, report)
                print(f"v28 离线时间线气泡演练：{args.output}")
            else:
                print(
                    f"v28 离线时间线气泡演练 {report['accepted']}/{report['total']}，"
                    f"捕获候选 {report['evidence']['candidate_raw_captured']}，"
                    "真实网络调用 0"
                )
            return (
                0
                if report["status"] == "completed"
                and report["accepted"] == report["total"]
                and report["evidence"]["reloaded_verified"]
                else 1
            )
        report = execute_live(
            args.run_dir,
            authorization=args.authorization,
            use_saved_key=args.use_saved_key,
            freeze_path=args.freeze,
        )
        print(
            f"v28 时间线气泡开发状态：{report['status']}，"
            f"外部调用 {report.get('external_model_calls_reported', 0)}"
        )
        return 0 if report.get("status") in {"completed", "stopped"} else 1
    except (DevelopmentError, FileExistsError, EvidenceVaultError) as error:
        code = getattr(error, "code", "OUTPUT_EXISTS")
        print(json.dumps({"ok": False, "code": code}, ensure_ascii=False))
        return 2
    except natural_adapters.AdapterError as error:
        print(json.dumps({"ok": False, "code": error.code}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "AUTHORIZATION",
    "DevelopmentError",
    "FREEZE_FORMAT",
    "FREEZE_PATH",
    "MAX_RUN_CAP_CNY",
    "OFFLINE_FORMAT",
    "OFFLINE_PATH",
    "OFFLINE_SYNTHETIC_KEY",
    "PLAN_FORMAT",
    "ProcessLocalRehearsalCipher",
    "REPORT_FORMAT",
    "ROOT_RUN_ID",
    "ScriptedGeneratorTransport",
    "ScriptedReviewerTransport",
    "boundary_metadata",
    "checkpoint",
    "create_freeze",
    "default_ledger_paths",
    "development_plan",
    "execute_live",
    "load_freeze",
    "main",
    "run_offline",
    "source_hashes",
    "verify_freeze",
    "write_new",
]
