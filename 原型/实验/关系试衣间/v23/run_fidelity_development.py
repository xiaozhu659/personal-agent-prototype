"""Plan, freeze, rehearse and explicitly run the v23 Flash-only development.

The ``offline`` command drives the real v23 adapter classes with injected
scripted HTTP transports and a synthetic key.  It opens no socket and proves
only protocol, budget and failure-closed wiring.  The ``live`` command is
disabled unless the caller supplies the exact v23 authorization marker, the
v23 and v22 freeze both verify, the output path is new, cumulative budget is
available and a credential source is explicitly selected.  Both real calls
use ``deepseek-flash``; the two ports and prompts are separate, but the model
is not an independent reviewer.

This module never reads a real profile or private answer and never overwrites
an existing report.  A model failure, uncertain transport or failed semantic
review is recorded without copying candidate or response text into the report.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from typing import Any, Callable


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[3]
PROTOTYPE = HERE.parents[2]
OPEN_SOURCE = HERE.parent.parent / "开源分身"
V22_ROOT = HERE.parent / "v22"
V20_ROOT = HERE.parent / "v20"
V38_ROOT = OPEN_SOURCE / "v38"
for directory in (
    PROTOTYPE,
    OPEN_SOURCE / "v22",
    V20_ROOT,
    V38_ROOT,
    V22_ROOT,
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from development_cases import (  # noqa: E402
    CATALOG_ID,
    canonical_sha256,
    development_cases,
    validate_case_set,
)
from fidelity_adapters import (  # noqa: E402
    AUTHORIZATION,
    GENERATOR_MAX_OUTPUT_TOKENS,
    GENERATOR_MODEL_ID,
    GENERATOR_PROVIDER_ID,
    MAX_CALLS_CEILING,
    MAX_PORT_RUN_CAP_CNY,
    REVIEWER_ID,
    REVIEWER_MAX_OUTPUT_TOKENS,
    REVIEWER_MODEL_ID,
    AdapterError,
    DeepSeekParaphraseGeneratorClient,
    DeepSeekSemanticFidelityReviewerClient,
    default_ledger_paths,
    generator_request_body,
    generator_reservation,
    reviewer_request_body,
    reviewer_reservation,
)
from fidelity_contract import (  # noqa: E402
    FIXED_UNCERTAINTY,
    CandidateBundle,
    FidelityError,
    case_frame,
    generation_request,
    review_request,
)
from flash_execution import execute_flash_case  # noqa: E402
from offline_fixture_ports import (  # noqa: E402
    OfflineFaithfulReviewerFixture,
    OfflineParaphraseGenerator,
)
from v22_client import budget_inventory  # noqa: E402
import run_offline as v22_offline  # noqa: E402


ARTIFACTS = HERE / "artifacts"
FREEZE_PATH = ARTIFACTS / "development-freeze-v2.json"
V22_FREEZE_PATH = V22_ROOT / "artifacts" / "development-freeze-v1.json"
FREEZE_FORMAT = "relationship-fitting-room-v23-fidelity-freeze-v2"
PLAN_FORMAT = "relationship-fitting-room-v23-fidelity-plan-v2"
REPORT_FORMAT = "relationship-fitting-room-v23-offline-transport-rehearsal-v2"
LIVE_REPORT_FORMAT = "relationship-fitting-room-v23-fidelity-development-report-v2"
MAX_RUN_CAP_CNY = Decimal("3.00")
OFFLINE_SYNTHETIC_KEY = "sk-v23-offline-fixture-00000001"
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


def _reviewer_upper_bound_request(case: dict[str, Any]) -> dict[str, Any]:
    """Return a syntactically equivalent reviewer request with worst-case text.

    A v22 candidate text has at most 300 characters.  A control character can
    expand to six ASCII bytes under JSON escaping, which is larger than raw
    UTF-8 for ordinary BMP or supplementary characters.  The actual candidate
    digest is always 64 lowercase hexadecimal characters.
    """

    placeholder = "\x01" * 300
    rendered = placeholder + " " + FIXED_UNCERTAINTY
    bundle = CandidateBundle(
        frame=case_frame(case),
        candidate={
            "claims": [{"text": placeholder}],
            "follow_up": None,
        },
        v38_review={},
        rendered_text=rendered,
        candidate_digest="f" * 64,
        context_evidence_ids=(),
    )
    return review_request(case, bundle)


def development_plan(
    cases: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    selected = validate_case_set(
        development_cases() if cases is None else cases
    )
    if len(selected) > MAX_CALLS_CEILING:
        raise DevelopmentError("v23 计划超过单端口调用上限", code="CALL_LIMIT")
    rows: list[dict[str, Any]] = []
    generation_total = Decimal("0")
    review_upper_total = Decimal("0")
    for case in selected:
        generation_body = generator_request_body(generation_request(case))
        generation_held = generator_reservation(len(generation_body))
        upper_review_body = reviewer_request_body(
            _reviewer_upper_bound_request(case)
        )
        review_held = reviewer_reservation(len(upper_review_body))
        generation_total += generation_held
        review_upper_total += review_held
        frame = case_frame(case)
        rows.append(
            {
                "case_id": case["case_id"],
                "frame_digest": frame["frame_digest"],
                "generation_request_bytes": len(generation_body),
                "generation_reservation_cny": str(generation_held),
                "generation_request_digest": hashlib.sha256(
                    generation_body
                ).hexdigest(),
                "reviewer_upper_bound_request_bytes": len(upper_review_body),
                "reviewer_upper_bound_reservation_cny": str(review_held),
                "planned_generator_calls": 1,
                "planned_reviewer_calls": 1,
            }
        )
    combined = generation_total + review_upper_total
    if (
        generation_total > MAX_PORT_RUN_CAP_CNY
        or review_upper_total > MAX_PORT_RUN_CAP_CNY
        or combined > MAX_RUN_CAP_CNY
    ):
        raise DevelopmentError("v23 计划超过保守预算硬上限", code="BUDGET_LIMIT")
    return {
        "format": PLAN_FORMAT,
        "catalog_id": CATALOG_ID,
        "generator": {
            "provider_id": GENERATOR_PROVIDER_ID,
            "model_id": GENERATOR_MODEL_ID,
            "max_calls": len(rows),
            "max_output_tokens_per_request": GENERATOR_MAX_OUTPUT_TOKENS,
            "conservative_reservation_cny": str(generation_total),
            "run_cap_cny": str(generation_total),
        },
        "reviewer": {
            "reviewer_id": REVIEWER_ID,
            "model_id": REVIEWER_MODEL_ID,
            "max_calls": len(rows),
            "max_output_tokens_per_request": REVIEWER_MAX_OUTPUT_TOKENS,
            "conservative_reservation_cny": str(review_upper_total),
            "run_cap_cny": str(review_upper_total),
            "planning_basis": "worst_case_valid_candidate_serialization",
        },
        "max_external_model_calls": len(rows) * 2,
        "combined_conservative_reservation_cny": str(combined),
        "combined_run_cap_cny": str(MAX_RUN_CAP_CNY),
        "cases": rows,
    }


def source_hashes() -> dict[str, str]:
    paths = [
        HERE / "fidelity_adapters.py",
        HERE / "flash_execution.py",
        HERE / "run_fidelity_development.py",
        V22_ROOT / "fidelity_contract.py",
        V22_ROOT / "development_cases.py",
        V22_ROOT / "offline_fixture_ports.py",
        V22_ROOT / "run_offline.py",
        V22_FREEZE_PATH,
        V20_ROOT / "generation_port.py",
        V20_ROOT / "typed_expression.py",
        V38_ROOT / "v38_protocol.py",
        V38_ROOT / "v38_typed.py",
        OPEN_SOURCE / "v22" / "v22_client.py",
        PROTOTYPE / "deepseek_client.py",
        PROTOTYPE / "local_credentials.py",
        PROTOTYPE / "model_profiles.py",
    ]
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise FileNotFoundError("v23 绑定源码缺失：" + ", ".join(missing))
    return {
        str(path.relative_to(PROJECT)).replace("\\", "/"): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in sorted(paths)
    }


def _load_v22_freeze(path: Path = V22_FREEZE_PATH) -> tuple[dict[str, Any], str]:
    try:
        raw = Path(path).read_bytes()
        record = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_object,
        )
        v22_offline.verify_freeze(record)
    except DevelopmentError:
        raise
    except Exception:
        raise DevelopmentError(
            "v22 上游冻结无法验证",
            code="UPSTREAM_FREEZE_INVALID",
        ) from None
    return record, hashlib.sha256(raw).hexdigest()


def create_freeze(upstream_path: Path = V22_FREEZE_PATH) -> dict[str, Any]:
    upstream, upstream_file_sha256 = _load_v22_freeze(upstream_path)
    cases = validate_case_set(upstream["cases"])
    plan = development_plan(cases)
    record: dict[str, Any] = {
        "format": FREEZE_FORMAT,
        "catalog_id": CATALOG_ID,
        "fresh_development_only": True,
        "real_profile_or_key_access": False,
        "formal_holdout": False,
        "authorization_marker": AUTHORIZATION,
        "live_requires_separate_authorization": True,
        "real_model_calls_executed": 0,
        "upstream_v22_freeze_file_sha256": upstream_file_sha256,
        "upstream_v22_freeze_sha256": upstream["freeze_sha256"],
        "cases": cases,
        "case_set_sha256": canonical_sha256(cases),
        "plan": plan,
        "source_hashes": source_hashes(),
    }
    record["freeze_sha256"] = canonical_sha256(record)
    return record


def verify_freeze(record: object) -> dict[str, Any]:
    expected_keys = {
        "format",
        "catalog_id",
        "fresh_development_only",
        "real_profile_or_key_access",
        "formal_holdout",
        "authorization_marker",
        "live_requires_separate_authorization",
        "real_model_calls_executed",
        "upstream_v22_freeze_file_sha256",
        "upstream_v22_freeze_sha256",
        "cases",
        "case_set_sha256",
        "plan",
        "source_hashes",
        "freeze_sha256",
    }
    if not isinstance(record, dict) or set(record) != expected_keys:
        raise DevelopmentError("v23 冻结结构无效", code="FREEZE_INVALID")
    body = {
        key: value for key, value in record.items() if key != "freeze_sha256"
    }
    if record["freeze_sha256"] != canonical_sha256(body):
        raise DevelopmentError("v23 冻结摘要不一致", code="FREEZE_TAMPERED")
    cases = validate_case_set(record["cases"])
    upstream, upstream_file_sha256 = _load_v22_freeze()
    if (
        record["format"] != FREEZE_FORMAT
        or record["catalog_id"] != CATALOG_ID
        or record["fresh_development_only"] is not True
        or record["real_profile_or_key_access"] is not False
        or record["formal_holdout"] is not False
        or record["authorization_marker"] != AUTHORIZATION
        or record["live_requires_separate_authorization"] is not True
        or record["real_model_calls_executed"] != 0
        or record["upstream_v22_freeze_file_sha256"] != upstream_file_sha256
        or record["upstream_v22_freeze_sha256"] != upstream["freeze_sha256"]
        or record["cases"] != upstream["cases"]
        or record["case_set_sha256"] != canonical_sha256(cases)
        or record["plan"] != development_plan(cases)
        or record["source_hashes"] != source_hashes()
    ):
        raise DevelopmentError("v23 冻结内容、上游或源码已漂移", code="FREEZE_DRIFT")
    return deepcopy(cases)


def write_new(path: Path, value: object) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def checkpoint(path: Path, value: object) -> None:
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    temporary.replace(path)


def load_freeze(path: Path = FREEZE_PATH) -> dict[str, Any]:
    try:
        record = json.loads(
            Path(path).read_text(encoding="utf-8"),
            object_pairs_hook=_unique_object,
        )
    except (OSError, ValueError, TypeError):
        raise DevelopmentError(
            "v23 冻结无法读取",
            code="FREEZE_INVALID",
        ) from None
    verify_freeze(record)
    return record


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
                "system_fingerprint": "v23-offline-scripted-transport",
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")


class ScriptedGeneratorTransport(_ScriptedModelTransport):
    def __init__(self) -> None:
        super().__init__()
        self._fixture = OfflineParaphraseGenerator()

    def post(self, url, body, headers, timeout):
        self.posts += 1
        model, request = self._decode(body)
        if model != GENERATOR_MODEL_ID:
            raise AssertionError("脚本运输收到的生成模型不符")
        content = self._fixture.generate(request)
        return self._response(
            body=body,
            model_id=GENERATOR_MODEL_ID,
            content=content,
            completion_tokens=90,
        )


class ScriptedReviewerTransport(_ScriptedModelTransport):
    def __init__(self) -> None:
        super().__init__()
        self._fixture = OfflineFaithfulReviewerFixture()

    def post(self, url, body, headers, timeout):
        self.posts += 1
        model, request = self._decode(body)
        if model != REVIEWER_MODEL_ID:
            raise AssertionError("脚本运输收到的复核模型不符")
        content = self._fixture.review(request)
        return self._response(
            body=body,
            model_id=REVIEWER_MODEL_ID,
            content=content,
            completion_tokens=140,
        )


def _run_clients(
    cases: list[dict[str, Any]],
    generator: DeepSeekParaphraseGeneratorClient,
    reviewer: DeepSeekSemanticFidelityReviewerClient,
) -> tuple[list[dict[str, Any]], str]:
    rows: list[dict[str, Any]] = []
    fatal_code = ""
    for case in cases:
        before_generation = generator.snapshot()
        before_review = reviewer.snapshot()
        accepted = False
        code = ""
        row: dict[str, Any] = {"case_id": case["case_id"]}
        try:
            row.update(execute_flash_case(case, generator, reviewer))
            accepted = True
        except FidelityError as error:
            code = error.code
        except Exception as error:
            code = str(getattr(error, "code", "FIDELITY_DEVELOPMENT_FAILED"))
        after_generation = generator.snapshot()
        after_review = reviewer.snapshot()
        row.update(
            {
                "case_id": case["case_id"],
                "accepted": accepted,
                "result_code": code,
                "generation_calls_delta": (
                    after_generation["generation_calls"]
                    - before_generation["generation_calls"]
                ),
                "review_calls_delta": (
                    after_review["review_calls"]
                    - before_review["review_calls"]
                ),
            }
        )
        rows.append(row)
        if code in FATAL_RESULT_CODES:
            fatal_code = code
            break
    return rows, fatal_code


def run_offline(
    cases: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    selected = validate_case_set(
        development_cases() if cases is None else cases
    )
    plan = development_plan(selected)
    generation_transport = ScriptedGeneratorTransport()
    reviewer_transport = ScriptedReviewerTransport()
    with tempfile.TemporaryDirectory(prefix="dorm-v23-offline-") as temporary:
        root = Path(temporary)
        generation_ledger, reviewer_ledger = default_ledger_paths(root)
        generator = DeepSeekParaphraseGeneratorClient(
            generation_ledger,
            authorization=AUTHORIZATION,
            max_calls=plan["generator"]["max_calls"],
            run_cap=Decimal(plan["generator"]["run_cap_cny"]),
            credential_loader=lambda: OFFLINE_SYNTHETIC_KEY,
            transport=generation_transport,
            budget_reader=lambda _root: {"remaining_cny": "100"},
        )
        reviewer = DeepSeekSemanticFidelityReviewerClient(
            reviewer_ledger,
            authorization=AUTHORIZATION,
            max_calls=plan["reviewer"]["max_calls"],
            run_cap=Decimal(plan["reviewer"]["run_cap_cny"]),
            credential_loader=lambda: OFFLINE_SYNTHETIC_KEY,
            transport=reviewer_transport,
            budget_reader=lambda _root: {"remaining_cny": "100"},
        )
        rows, fatal_code = _run_clients(selected, generator, reviewer)
        generation_summary = generator.ledger.summary()
        reviewer_summary = reviewer.ledger.summary()
        generation_audits = generator.audits
        reviewer_audits = reviewer.audits
    accepted = sum(bool(row["accepted"]) for row in rows)
    return {
        "format": REPORT_FORMAT,
        "mode": "offline_scripted_http_transport_rehearsal",
        "status": "stopped" if fatal_code else "completed",
        "fatal_code": fatal_code,
        "offline": True,
        "real_profile_or_key_access": False,
        "real_network_calls": 0,
        "scripted_generation_transport_posts": generation_transport.posts,
        "scripted_reviewer_transport_posts": reviewer_transport.posts,
        "scripted_external_model_calls_reported": (
            generator.external_model_calls + reviewer.external_model_calls
        ),
        "accepted": accepted,
        "rejected": len(rows) - accepted,
        "processed": len(rows),
        "total": len(selected),
        "rows": rows,
        "generator_audits": generation_audits,
        "reviewer_audits": reviewer_audits,
        "generator_ledger": generation_summary,
        "reviewer_ledger": reviewer_summary,
        "automatic_scripted_acceptance_is_not_semantic_quality": True,
        "scripted_reviewer_is_not_an_nlu_or_real_model": True,
        "same_flash_model_two_call_review": True,
        "review_model_independence": False,
    }


def execute_live(
    output: Path,
    *,
    authorization: str | None,
    use_saved_key: bool = False,
    credential_loader: Callable[[], str] | None = None,
    generator_transport=None,
    reviewer_transport=None,
    budget_reader: Callable[[Path], dict[str, Any]] = budget_inventory,
    generation_ledger_path: Path | None = None,
    reviewer_ledger_path: Path | None = None,
    freeze_path: Path = FREEZE_PATH,
) -> dict[str, Any]:
    if authorization != AUTHORIZATION:
        raise DevelopmentError(
            "v23 真实自由措辞开发调用尚未得到精确授权",
            code="AUTHORIZATION_REQUIRED",
        )
    if credential_loader is None and not use_saved_key:
        raise DevelopmentError(
            "live 必须显式选择已保存 DPAPI 凭据或注入测试读取器",
            code="CREDENTIAL_SOURCE_REQUIRED",
        )
    output = Path(output)
    if output.exists() or output.with_suffix(output.suffix + ".tmp").exists():
        raise FileExistsError("v23 输出路径已存在，不覆盖、不自动重跑")

    record = load_freeze(freeze_path)
    cases = validate_case_set(record["cases"])
    plan = development_plan(cases)
    if plan != record["plan"]:
        raise DevelopmentError("v23 计划与冻结不一致", code="FREEZE_DRIFT")

    rehearsal = v22_offline.run_offline(cases)
    if rehearsal["accepted"] != rehearsal["total"]:
        raise DevelopmentError(
            "v23 上游 v22 离线复核未全通过",
            code="OFFLINE_REHEARSAL_FAILED",
        )

    if generation_ledger_path is None or reviewer_ledger_path is None:
        default_generation, default_reviewer = default_ledger_paths()
        generation_ledger_path = Path(generation_ledger_path or default_generation)
        reviewer_ledger_path = Path(reviewer_ledger_path or default_reviewer)
    generation_ledger_path = Path(generation_ledger_path)
    reviewer_ledger_path = Path(reviewer_ledger_path)
    if generation_ledger_path == reviewer_ledger_path:
        raise DevelopmentError(
            "v23 生成与复核必须使用独立费用台账",
            code="LEDGER_POLICY",
        )
    if generation_ledger_path.parent != reviewer_ledger_path.parent:
        raise DevelopmentError(
            "v23 双端口台账必须位于同一预算范围",
            code="LEDGER_POLICY",
        )
    ledger_root = generation_ledger_path.parent
    required = Decimal(plan["combined_conservative_reservation_cny"])
    if required > MAX_RUN_CAP_CNY:
        raise DevelopmentError("v23 计划超过本轮上限", code="BUDGET_LIMIT")
    try:
        inventory = budget_reader(ledger_root)
        remaining = Decimal(inventory["remaining_cny"])
    except Exception:
        raise DevelopmentError(
            "v23 累计预算状态无效",
            code="BUDGET_LIMIT",
        ) from None
    if not remaining.is_finite() or remaining < required:
        raise DevelopmentError("v23 累计预算不足", code="BUDGET_LIMIT")

    report: dict[str, Any] = {
        "format": LIVE_REPORT_FORMAT,
        "mode": "controlled_dual_port_fidelity_development",
        "status": "prepared",
        "offline": False,
        "real_profile_or_key_access": False,
        "formal_holdout": False,
        "plan": plan,
        "freeze_sha256": record["freeze_sha256"],
        "upstream_v22_freeze_sha256": record["upstream_v22_freeze_sha256"],
        "budget_before": inventory,
        "credential_sources": {
            "generator": "not_loaded",
            "reviewer": "not_loaded",
        },
    }
    write_new(output, report)
    generator: DeepSeekParaphraseGeneratorClient | None = None
    reviewer: DeepSeekSemanticFidelityReviewerClient | None = None
    try:
        generator = DeepSeekParaphraseGeneratorClient(
            generation_ledger_path,
            authorization=authorization,
            max_calls=plan["generator"]["max_calls"],
            run_cap=Decimal(plan["generator"]["run_cap_cny"]),
            credential_loader=credential_loader,
            transport=generator_transport,
            budget_reader=budget_reader,
        )
        reviewer = DeepSeekSemanticFidelityReviewerClient(
            reviewer_ledger_path,
            authorization=authorization,
            max_calls=plan["reviewer"]["max_calls"],
            run_cap=Decimal(plan["reviewer"]["run_cap_cny"]),
            credential_loader=credential_loader,
            transport=reviewer_transport,
            budget_reader=budget_reader,
        )
        rows, fatal_code = _run_clients(cases, generator, reviewer)
        accepted = sum(bool(row["accepted"]) for row in rows)
        report.update(
            {
                "status": "stopped" if fatal_code else "completed",
                "fatal_code": fatal_code,
                "accepted": accepted,
                "rejected": len(rows) - accepted,
                "processed": len(rows),
                "total": len(cases),
                "rows": rows,
                "generator_transport_attempts": generator.external_model_calls,
                "reviewer_transport_attempts": reviewer.external_model_calls,
                "external_model_calls_reported": (
                    generator.external_model_calls
                    + reviewer.external_model_calls
                ),
                "generator_audits": generator.audits,
                "reviewer_audits": reviewer.audits,
                "automatic_acceptance_is_not_naturalness_or_semantic_quality": True,
                "same_flash_model_two_call_review": True,
                "review_model_independence": False,
            }
        )
    except KeyboardInterrupt:
        report.update(status="stopped", fatal_code="INTERRUPTED")
    except Exception as error:
        report.update(
            status="stopped",
            fatal_code=str(getattr(error, "code", "UNEXPECTED_FAILURE")),
        )
    if generator is not None:
        report["credential_sources"]["generator"] = generator.credential_source
        report["generator_ledger"] = generator.ledger.summary()
    if reviewer is not None:
        report["credential_sources"]["reviewer"] = reviewer.credential_source
        report["reviewer_ledger"] = reviewer.ledger.summary()
    try:
        report["budget_after"] = budget_reader(ledger_root)
    except Exception:
        report["budget_after"] = {"status": "unverified"}
    checkpoint(output, report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v23 双端口真实自由措辞开发准备与显式运行器"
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
    live_command.add_argument("--output", type=Path, required=True)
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
            print(f"v23 冻结完成：{args.output}")
            return 0
        if args.command == "offline":
            record = load_freeze(args.freeze)
            report = run_offline(record["cases"])
            if args.output is not None:
                write_new(args.output, report)
                print(f"v23 离线双端口记录：{args.output}")
            else:
                print(
                    f"v23 离线双端口 {report['accepted']}/{report['total']}，"
                    "真实网络调用 0"
                )
            return (
                0
                if report["accepted"] == report["total"]
                and report["status"] == "completed"
                else 1
            )
        report = execute_live(
            args.output,
            authorization=args.authorization,
            use_saved_key=args.use_saved_key,
            freeze_path=args.freeze,
        )
        print(
            f"v23 真实开发状态：{report['status']}，"
            f"传输尝试 {report.get('external_model_calls_reported', 0)}"
        )
        return 0 if report.get("status") in {"completed", "stopped"} else 1
    except (AdapterError, DevelopmentError, FileExistsError) as error:
        code = getattr(error, "code", "OUTPUT_EXISTS")
        print(json.dumps({"ok": False, "code": code}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "AUTHORIZATION",
    "DevelopmentError",
    "FREEZE_FORMAT",
    "FREEZE_PATH",
    "MAX_RUN_CAP_CNY",
    "OFFLINE_SYNTHETIC_KEY",
    "REPORT_FORMAT",
    "ScriptedGeneratorTransport",
    "ScriptedReviewerTransport",
    "checkpoint",
    "create_freeze",
    "development_plan",
    "execute_live",
    "load_freeze",
    "run_offline",
    "source_hashes",
    "verify_freeze",
    "write_new",
]
