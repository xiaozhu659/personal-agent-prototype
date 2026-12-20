"""Offline, single-case v44 rehearsal before any separately approved live run."""

from __future__ import annotations

import argparse
from copy import deepcopy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
for directory in (
    HERE,
    RELATIONSHIP / "v41",
    RELATIONSHIP / "v34",
    RELATIONSHIP / "v35",
    RELATIONSHIP / "v42",
    RELATIONSHIP / "v33",
    RELATIONSHIP / "v23",
    RELATIONSHIP / "v25",
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from controlled_provider import (  # noqa: E402
    ControlledDecisionProvider,
    DecisionPortError,
)
from expression_contract import execute_expression  # noqa: E402
from expression_projection import project_single_case  # noqa: E402
import integrated_pipeline as v42_pipeline  # noqa: E402
from life_cases import build_life_cases  # noqa: E402
from life_engine import run_life_simulation  # noqa: E402
from wire_fixtures import (  # noqa: E402
    DecisionReviewWireFixture,
    ExpressionGenerationWireFixture,
    ExpressionReviewWireFixture,
    SchemaPreflightDecisionGenerator,
    v35_adapters,
    v41_adapters,
)


CASE_ID = "V34LIFE-A"
MAX_DECISIONS = 8
MAX_EXPRESSION_CALLS = 8
MAX_GENERATOR_CALLS = 8
MAX_REVIEWER_CALLS = 8
MAX_EXTERNAL_CALLS = 32
REQUEST_CEILING_BYTES = 65_536
PROGRAM_CAP_CNY = Decimal("15.00")
RESERVED_AUTHORIZATION_MARKER = "V44_ONE_CASE_CONTROLLED_LIVE"

REHEARSAL_SCHEMA = "relationship-fitting-room-v44-offline-rehearsal-v1"
FREEZE_SCHEMA = "relationship-fitting-room-v44-development-freeze-v1"
PLAN_SCHEMA = "relationship-fitting-room-v44-one-case-live-plan-v1"
PROPOSAL_SCHEMA = "relationship-fitting-room-v44-authorization-proposal-v1"
ARTIFACTS = HERE / "artifacts"


class RehearsalError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


class CappedDecisionProvider:
    """Hard application cap in front of the frozen v33 decision loop."""

    provider_id = "v44-capped-v41-controlled-decision-port"

    def __init__(self, provider: ControlledDecisionProvider) -> None:
        self._provider = provider
        self._attempts = 0
        self.model_id = provider.model_id

    def snapshot(self):
        return self._provider.snapshot()

    def decide(self, context: Any):
        if self._attempts >= MAX_DECISIONS:
            raise DecisionPortError(
                "v44 单案决策调用达到程序硬上限，失败关闭",
                code="V44_DECISION_CAP_REACHED",
            )
        self._attempts += 1
        return self._provider.decide(context)


def _canonical_sha256(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _selected_case():
    matches = [item for item in build_life_cases() if item.case_id == CASE_ID]
    if len(matches) != 1:
        raise RehearsalError(
            "v44 必须唯一绑定一个合成多日案例",
            code="V44_CASE_BINDING_INVALID",
        )
    return matches[0]


def _reservations(byte_count: int = REQUEST_CEILING_BYTES) -> dict[str, str]:
    return {
        "decision_generation": str(
            v41_adapters.generator_reservation(byte_count)
        ),
        "decision_review": str(
            v41_adapters.reviewer_reservation(byte_count)
        ),
        "expression_generation": str(
            v35_adapters.generator_reservation(byte_count)
        ),
        "expression_review": str(
            v35_adapters.reviewer_reservation(byte_count)
        ),
    }


def _live_plan() -> dict[str, Any]:
    per_request = _reservations()
    port_caps = {
        key: str(Decimal(value) * 8)
        for key, value in per_request.items()
    }
    combined = sum((Decimal(value) for value in port_caps.values()), Decimal("0"))
    if combined > PROGRAM_CAP_CNY:
        raise RehearsalError(
            "v44 保守预留超过程序硬上限",
            code="V44_BUDGET_CAP_INVALID",
        )
    return {
        "schema": PLAN_SCHEMA,
        "case_count": 1,
        "case_id": CASE_ID,
        "model_id": "deepseek-flash",
        "planned_max_decisions": MAX_DECISIONS,
        "planned_max_expression_calls": MAX_EXPRESSION_CALLS,
        "planned_max_calls_by_port": {
            "decision_generation": MAX_GENERATOR_CALLS,
            "decision_review": MAX_REVIEWER_CALLS,
            "expression_generation": MAX_EXPRESSION_CALLS,
            "expression_review": MAX_EXPRESSION_CALLS,
        },
        "max_external_model_calls": MAX_EXTERNAL_CALLS,
        "request_byte_ceiling_each": REQUEST_CEILING_BYTES,
        "conservative_reservation_per_request_cny": per_request,
        "conservative_reservation_by_port_cny": port_caps,
        "combined_conservative_reservation_cny": str(combined),
        "program_hard_cap_cny": str(PROGRAM_CAP_CNY),
        "automatic_retry_allowed": False,
        "repair_or_rewrite_allowed": False,
        "failure_closes_run": True,
        "authorization_marker_reserved": RESERVED_AUTHORIZATION_MARKER,
        "real_authorization_granted": False,
        "saved_key_read": False,
        "real_profile_in_scope": False,
        "formal_holdout_in_scope": False,
    }


def _expression_view_map(
    cases: list[dict[str, Any]],
) -> tuple[
    list[dict[str, Any]],
    dict[tuple[str, str], dict[str, Any]],
]:
    generator = ExpressionGenerationWireFixture()
    reviewer = ExpressionReviewWireFixture()
    views: list[dict[str, Any]] = []
    for case in cases:
        view = execute_expression(
            case,
            generator,
            reviewer,
            allow_external_model_calls=False,
        )
        if view.get("external_model_calls") != 0:
            raise RehearsalError(
                "假表达端口报告了外部模型调用",
                code="V44_EXPRESSION_BOUNDARY_INVALID",
            )
        views.append(view)
    if len(views) > MAX_EXPRESSION_CALLS:
        raise RehearsalError(
            "v44 表达调用超过程序硬上限",
            code="V44_EXPRESSION_CAP_REACHED",
        )
    generator_summary = generator.summary()
    reviewer_summary = reviewer.summary()
    expected = len(views)
    if (
        generator_summary["generation_calls"] != expected
        or reviewer_summary["review_calls"] != expected
        or generator_summary["external_model_calls"] != 0
        or reviewer_summary["external_model_calls"] != 0
    ):
        raise RehearsalError(
            "v44 表达假运输计数无效",
            code="V44_EXPRESSION_ACCOUNTING_INVALID",
        )
    return views, {
        ("ports", "generator"): generator_summary,
        ("ports", "reviewer"): reviewer_summary,
    }  # type: ignore[return-value]


def _present_case(
    *,
    report: dict[str, Any],
    views: list[dict[str, Any]],
) -> dict[str, Any]:
    by_decision = {
        view["decision_id"]: view
        for view in views
    }
    timeline: list[dict[str, Any]] = []
    consumed: set[str] = set()
    for sequence, source_entry in enumerate(report["timeline"], start=1):
        view = None
        if source_entry["kind"] == "public_decision":
            decision_id = source_entry["decision_id"]
            view = by_decision.get(decision_id)
            if view is None:
                raise RehearsalError(
                    "公开决定缺少已演练的表达",
                    code="V44_EXPRESSION_MAPPING_INVALID",
                )
            consumed.add(decision_id)
        timeline.append(v42_pipeline._timeline_entry(
            sequence=sequence,
            source_entry=source_entry,
            view=view,
        ))
    if consumed != set(by_decision):
        raise RehearsalError(
            "表达结果与公开决定并非一一对应",
            code="V44_EXPRESSION_MAPPING_INVALID",
        )
    dialogue = sum(item["channel"] == "dialogue" for item in timeline)
    replay_steps = [{
        "step": entry["sequence"],
        "entry_id": entry["entry_id"],
        "time_label": entry["time_label"],
        "channel": entry["channel"],
        "speaker_id": (
            entry["public_presentation"].get("speaker_id")
            if entry["channel"] == "dialogue"
            else None
        ),
    } for entry in timeline]
    case: dict[str, Any] = {
        "schema": v42_pipeline.CASE_SCHEMA,
        "case_id": CASE_ID,
        "title": report["title"],
        "planned_days": report["planned_days"],
        "participant_order": list(_selected_case().participant_order),
        "source_report_sha256": report["report_sha256"],
        "timeline": timeline,
        "replay": {
            "schema": v42_pipeline.REPLAY_SCHEMA,
            "kind": "ordered_read_only_manifest",
            "executes_agents": False,
            "external_model_calls": 0,
            "step_count": len(replay_steps),
            "steps": replay_steps,
        },
        "outcomes": {
            "arrangements": deepcopy(report["arrangements"]),
            "open_items": deepcopy(report["open_items"]),
            "pending_human": deepcopy(report["pending_human"]),
            "final_agents": deepcopy(report["final_agents"]),
            "source_counts": deepcopy(report["counts"]),
        },
        "counts": {
            "timeline_entries": len(timeline),
            "dialogue_bubbles": dialogue,
            "host_records": len(timeline) - dialogue,
            "arrangements": len(report["arrangements"]),
            "open_items": len(report["open_items"]),
            "pending_human": len(report["pending_human"]),
        },
        "completion": {
            "days_started": report["days_started"],
            "completed_planned_period": report["completed_planned_period"],
            "stopped_by_explicit_exit": report["stopped_by_explicit_exit"],
            "stopped_at_entry_id": report["stopped_at_entry_id"],
        },
        "external_model_calls": 0,
        "simulation_only": True,
    }
    v42_pipeline._seal(case, "artifact_sha256")
    v42_pipeline.validate_case(case)
    return case


def run_offline_rehearsal() -> dict[str, Any]:
    """Run exactly one synthetic case through fake v41/v35 wire transports."""

    life_case = _selected_case()
    decision_generator = SchemaPreflightDecisionGenerator()
    decision_reviewer = DecisionReviewWireFixture()
    controlled = ControlledDecisionProvider(
        decision_generator,
        decision_reviewer,
        allow_external_model_calls=False,
    )
    capped = CappedDecisionProvider(controlled)
    outcome = run_life_simulation(life_case, provider=capped)
    report = outcome.to_public_dict()
    decision_count = report["counts"]["decisions"]
    if decision_count > MAX_DECISIONS:
        raise RehearsalError(
            "演练决策数超过程序硬上限",
            code="V44_DECISION_CAP_REACHED",
        )

    expression_cases = project_single_case(
        case_id=CASE_ID,
        report=report,
    )
    if len(expression_cases) != decision_count:
        raise RehearsalError(
            "接受的决定与表达输入不是一一对应",
            code="V44_EXPRESSION_MAPPING_INVALID",
        )
    views, expression_ports = _expression_view_map(expression_cases)
    prepared_case = _present_case(report=report, views=views)

    generator_summary = decision_generator.summary()
    reviewer_summary = decision_reviewer.summary()
    if (
        generator_summary["generation_calls"] != decision_count
        or reviewer_summary["review_calls"] != decision_count
        or generator_summary["external_model_calls"] != 0
        or reviewer_summary["external_model_calls"] != 0
        or generator_summary["local_schema_preflight_calls"] != decision_count
        or generator_summary["frozen_parser_checked_calls"] != decision_count
    ):
        raise RehearsalError(
            "v44 决策假运输计数或预检次数无效",
            code="V44_DECISION_ACCOUNTING_INVALID",
        )
    rehearsal: dict[str, Any] = {
        "schema": REHEARSAL_SCHEMA,
        "case_count": 1,
        "case_id": CASE_ID,
        "decision": {
            "accepted_count": decision_count,
            "public_attempts": controlled.public_attempts,
            "ports": {
                "generator": generator_summary,
                "reviewer": reviewer_summary,
            },
            "schema_preflight_before_scripted_review": True,
            "strict_v41_parser_remained_authoritative": True,
            "native_json_schema_endpoint_support": False,
            "fallback": "local_schema_subset_preflight_then_v41_strict_parser",
        },
        "expression": {
            "accepted_count": len(views),
            "ports": {
                "generator": expression_ports[("ports", "generator")],
                "reviewer": expression_ports[("ports", "reviewer")],
            },
            "real_model_output": False,
        },
        "life": {
            "report_sha256": report["report_sha256"],
            "counts": deepcopy(report["counts"]),
            "outcomes": {
                "arrangements": len(report["arrangements"]),
                "open_items": len(report["open_items"]),
                "pending_human": len(report["pending_human"]),
            },
        },
        "prepared_v43_case": deepcopy(prepared_case),
        "v43_compatible_artifact_sha256": prepared_case["artifact_sha256"],
        "real_model_output": False,
        "external_model_calls": 0,
        "fake_transport_only": True,
        "api_key_access": False,
        "network_access": False,
        "real_profile_access": False,
        "private_answer_access": False,
        "formal_holdout": False,
        "simulation_only": True,
        "real_chain_completed": False,
        "live_authorization_required": True,
    }
    rehearsal["artifact_sha256"] = _canonical_sha256(rehearsal)
    return {
        "rehearsal": rehearsal,
        "prepared_case": prepared_case,
        "plan": _live_plan(),
    }


def source_hashes() -> dict[str, str]:
    paths = {
        "原型/实验/关系试衣间/v44/schema_preflight.py": HERE / "schema_preflight.py",
        "原型/实验/关系试衣间/v44/wire_fixtures.py": HERE / "wire_fixtures.py",
        "原型/实验/关系试衣间/v44/expression_projection.py": HERE / "expression_projection.py",
        "原型/实验/关系试衣间/v44/run_rehearsal.py": HERE / "run_rehearsal.py",
        "原型/实验/关系试衣间/v44/preview_archive.py": HERE / "preview_archive.py",
        "原型/实验/关系试衣间/v35/expression_contract.py": RELATIONSHIP / "v35" / "expression_contract.py",
        "原型/实验/关系试衣间/v35/natural_adapters.py": RELATIONSHIP / "v35" / "natural_adapters.py",
        "原型/实验/关系试衣间/v41/controlled_provider.py": RELATIONSHIP / "v41" / "controlled_provider.py",
        "原型/实验/关系试衣间/v41/decision_contract.py": RELATIONSHIP / "v41" / "decision_contract.py",
        "原型/实验/关系试衣间/v41/natural_adapters.py": RELATIONSHIP / "v41" / "natural_adapters.py",
        "原型/实验/关系试衣间/v42/contract_tooling.py": RELATIONSHIP / "v42" / "contract_tooling.py",
        "原型/实验/关系试衣间/v42/integrated_pipeline.py": RELATIONSHIP / "v42" / "integrated_pipeline.py",
        "原型/实验/关系试衣间/v34/life_engine.py": RELATIONSHIP / "v34" / "life_engine.py",
        "原型/实验/关系试衣间/v34/life_cases.py": RELATIONSHIP / "v34" / "life_cases.py",
    }
    return {
        name: _file_sha256(path)
        for name, path in sorted(paths.items())
    }


def build_freeze(result: dict[str, Any]) -> dict[str, Any]:
    rehearsal = result["rehearsal"]
    freeze: dict[str, Any] = {
        "schema": FREEZE_SCHEMA,
        "scope": "one synthetic multi-day case, fake transports only",
        "case_id": CASE_ID,
        "model_id": "deepseek-flash",
        "plan": deepcopy(result["plan"]),
        "rehearsal_artifact_sha256": rehearsal["artifact_sha256"],
        "prepared_case_artifact_sha256": result["prepared_case"][
            "artifact_sha256"
        ],
        "source_hashes": source_hashes(),
        "real_authorization_granted": False,
        "real_model_calls": 0,
        "api_key_access": False,
        "network_access": False,
        "real_profile_in_scope": False,
        "formal_holdout_in_scope": False,
    }
    freeze["freeze_sha256"] = _canonical_sha256(freeze)
    return freeze


def verify_freeze(record: object) -> dict[str, Any]:
    if not isinstance(record, dict) or record.get("schema") != FREEZE_SCHEMA:
        raise RehearsalError("v44 冻结结构无效", code="V44_FREEZE_INVALID")
    stored = record.get("freeze_sha256")
    material = deepcopy(record)
    material.pop("freeze_sha256", None)
    if stored != _canonical_sha256(material):
        raise RehearsalError("v44 冻结内部摘要不符", code="V44_FREEZE_DRIFT")
    if record.get("source_hashes") != source_hashes():
        raise RehearsalError("v44 源码哈希漂移", code="V44_FREEZE_DRIFT")
    if record.get("real_authorization_granted") is not False:
        raise RehearsalError(
            "v44 离线冻结不得携带真实授权",
            code="V44_LIVE_AUTHORIZATION_NOT_GRANTED",
        )
    return {
        "ok": True,
        "freeze_sha256": stored,
        "source_file_count": len(record["source_hashes"]),
        "real_authorization_granted": False,
    }


def authorization_proposal(freeze: dict[str, Any]) -> dict[str, Any]:
    proposal: dict[str, Any] = {
        "schema": PROPOSAL_SCHEMA,
        "title": "v44 单案真实链路调用授权建议（尚未授权）",
        "freeze_sha256": freeze["freeze_sha256"],
        "model": "deepseek-flash",
        "case_id": CASE_ID,
        "scope": (
            "仅一个全新合成多日案例；生成、同模型二次复核、"
            "受控表达生成与同模型二次复核"
        ),
        "hard_limits": {
            "decisions": MAX_DECISIONS,
            "external_model_calls": MAX_EXTERNAL_CALLS,
            "calls_by_port": {
                "decision_generation": MAX_GENERATOR_CALLS,
                "decision_review": MAX_REVIEWER_CALLS,
                "expression_generation": MAX_EXPRESSION_CALLS,
                "expression_review": MAX_EXPRESSION_CALLS,
            },
        },
        "budget": {
            "combined_conservative_reservation_cny": freeze["plan"][
                "combined_conservative_reservation_cny"
            ],
            "program_hard_cap_cny": freeze["plan"]["program_hard_cap_cny"],
            "not_actual_bill": True,
        },
        "authorization_marker_reserved": RESERVED_AUTHORIZATION_MARKER,
        "new_run_directory_outside_repository_required": True,
        "new_version_specific_ledgers_required": True,
        "automatic_retry_fixup_scope_expansion_allowed": False,
        "real_authorization_granted": False,
        "decision": "等待负责人另行明确批准后，才可实现并执行 live 入口",
    }
    proposal["proposal_sha256"] = _canonical_sha256(proposal)
    return proposal


def _write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v44 单案假运输演练、冻结与授权建议"
    )
    parser.add_argument("--output-dir", type=Path, default=ARTIFACTS)
    parser.add_argument(
        "--preview-database",
        type=Path,
        help="可选：另建一个全新的 v43 单案预览数据库，不触碰默认库",
    )
    args = parser.parse_args(argv)
    result = run_offline_rehearsal()
    freeze = build_freeze(result)
    verification = verify_freeze(freeze)
    proposal = authorization_proposal(freeze)
    _write(
        args.output_dir / "offline-rehearsal-v1.json",
        result["rehearsal"],
    )
    _write(
        args.output_dir / "prepared-case-v44.json",
        result["prepared_case"],
    )
    _write(
        args.output_dir / "development-freeze-v1.json",
        freeze,
    )
    _write(
        args.output_dir / "authorization-proposal-v1.json",
        proposal,
    )
    preview = None
    if args.preview_database is not None:
        from preview_archive import seed_preview

        preview = seed_preview(
            args.preview_database,
            result["prepared_case"],
        )
    summary = {
        "ok": True,
        "case_id": CASE_ID,
        "decision_count": result["rehearsal"]["decision"]["accepted_count"],
        "expression_count": result["rehearsal"]["expression"]["accepted_count"],
        "timeline_entry_count": result["prepared_case"]["counts"][
            "timeline_entries"
        ],
        "external_model_calls": 0,
        "fake_transport_requests": sum(
            len(result["rehearsal"][stage]["ports"][port][
                "actual_request_bytes"
            ])
            for stage in ("decision", "expression")
            for port in ("generator", "reviewer")
        ),
        "combined_conservative_reservation_cny": result["plan"][
            "combined_conservative_reservation_cny"
        ],
        "real_authorization_granted": False,
        "freeze": verification,
        "preview_archive": preview,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
