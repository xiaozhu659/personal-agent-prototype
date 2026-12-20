"""Plan, freeze and rehearse the v22 semantic-fidelity protocol offline.

This runner intentionally has no ``live`` command, credential loader, network
transport or billing ledger.  A future real implementation must be a new
isolated, separately frozen and explicitly authorized version.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[3]
V20_ROOT = HERE.parent / "v20"
OPEN_SOURCE = HERE.parent.parent / "开源分身"
V38_ROOT = OPEN_SOURCE / "v38"
for directory in (V20_ROOT, V38_ROOT, HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from development_cases import (  # noqa: E402
    CATALOG_ID,
    canonical_sha256,
    development_cases,
    validate_case_set,
)
from fidelity_contract import FidelityError, case_frame, execute_case  # noqa: E402
from offline_fixture_ports import (  # noqa: E402
    OfflineFaithfulReviewerFixture,
    OfflineParaphraseGenerator,
)


ARTIFACTS = HERE / "artifacts"
FREEZE_PATH = ARTIFACTS / "development-freeze-v1.json"
FREEZE_FORMAT = "relationship-fitting-room-v22-fidelity-freeze-v1"
PLAN_FORMAT = "relationship-fitting-room-v22-fidelity-plan-v1"
REPORT_FORMAT = "relationship-fitting-room-v22-offline-rehearsal-v1"


class OfflineDevelopmentError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def development_plan(cases: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    selected = validate_case_set(
        development_cases() if cases is None else cases
    )
    rows = []
    for case in selected:
        frame = case_frame(case)
        rows.append(
            {
                "case_id": case["case_id"],
                "frame_id": frame["frame_id"],
                "frame_digest": frame["frame_digest"],
                "meaning_atoms": len(frame["atoms"]),
                "planned_generator_calls": 1,
                "planned_reviewer_calls": 1,
                "planned_external_model_calls": 0,
            }
        )
    return {
        "format": PLAN_FORMAT,
        "catalog_id": CATALOG_ID,
        "max_cases": len(rows),
        "real_model_calls_allowed": 0,
        "cases": rows,
    }


def source_hashes() -> dict[str, str]:
    paths = [
        HERE / "fidelity_contract.py",
        HERE / "development_cases.py",
        HERE / "offline_fixture_ports.py",
        HERE / "run_offline.py",
        V20_ROOT / "generation_port.py",
        V20_ROOT / "typed_expression.py",
        V38_ROOT / "v38_protocol.py",
        V38_ROOT / "v38_typed.py",
    ]
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise FileNotFoundError("v22 绑定源码缺失：" + ", ".join(missing))
    return {
        str(path.relative_to(PROJECT)).replace("\\", "/"): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in sorted(paths)
    }


def create_freeze() -> dict[str, Any]:
    cases = validate_case_set(development_cases())
    record: dict[str, Any] = {
        "format": FREEZE_FORMAT,
        "catalog_id": CATALOG_ID,
        "fresh_development_only": True,
        "real_profile_or_key_access": False,
        "formal_holdout": False,
        "live_transport_included": False,
        "cases": cases,
        "case_set_sha256": canonical_sha256(cases),
        "plan": development_plan(cases),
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
        "live_transport_included",
        "cases",
        "case_set_sha256",
        "plan",
        "source_hashes",
        "freeze_sha256",
    }
    if not isinstance(record, dict) or set(record) != expected_keys:
        raise OfflineDevelopmentError("v22 冻结结构无效", code="FREEZE_INVALID")
    body = {key: value for key, value in record.items() if key != "freeze_sha256"}
    if record["freeze_sha256"] != canonical_sha256(body):
        raise OfflineDevelopmentError("v22 冻结摘要不一致", code="FREEZE_TAMPERED")
    cases = validate_case_set(record["cases"])
    if (
        record["format"] != FREEZE_FORMAT
        or record["catalog_id"] != CATALOG_ID
        or record["fresh_development_only"] is not True
        or record["real_profile_or_key_access"] is not False
        or record["formal_holdout"] is not False
        or record["live_transport_included"] is not False
        or record["case_set_sha256"] != canonical_sha256(cases)
        or record["plan"] != development_plan(cases)
        or record["source_hashes"] != source_hashes()
    ):
        raise OfflineDevelopmentError("v22 冻结内容或源码已漂移", code="FREEZE_DRIFT")
    return deepcopy(cases)


def write_new(path: Path, value: object) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def load_freeze(path: Path = FREEZE_PATH) -> dict[str, Any]:
    try:
        record = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        raise OfflineDevelopmentError("v22 冻结无法读取", code="FREEZE_INVALID") from None
    verify_freeze(record)
    return record


def run_offline(cases: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    selected = validate_case_set(
        development_cases() if cases is None else cases
    )
    generator = OfflineParaphraseGenerator()
    reviewer = OfflineFaithfulReviewerFixture()
    rows: list[dict[str, Any]] = []
    for case in selected:
        try:
            row = execute_case(case, generator, reviewer)
        except FidelityError as error:
            row = {
                "case_id": case["case_id"],
                "accepted": False,
                "result_code": error.code,
            }
        except Exception as error:
            row = {
                "case_id": case["case_id"],
                "accepted": False,
                "result_code": getattr(error, "code", "OFFLINE_REHEARSAL_FAILED"),
            }
        rows.append(row)
    generator_snapshot = generator.snapshot()
    reviewer_snapshot = reviewer.snapshot()
    return {
        "format": REPORT_FORMAT,
        "mode": "offline_scripted_contract_rehearsal",
        "status": "completed",
        "offline": True,
        "real_profile_or_key_access": False,
        "real_model_calls_allowed": 0,
        "external_model_calls": (
            generator_snapshot["external_model_calls"]
            + reviewer_snapshot["external_model_calls"]
        ),
        "scripted_generator_calls": generator_snapshot["generation_calls"],
        "scripted_reviewer_calls": reviewer_snapshot["review_calls"],
        "accepted": sum(bool(row["accepted"]) for row in rows),
        "rejected": sum(not bool(row["accepted"]) for row in rows),
        "total": len(selected),
        "rows": rows,
        "automatic_scripted_acceptance_is_not_semantic_quality": True,
        "reviewer_fixture_is_not_an_nlu_or_real_model": True,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="v22 自由措辞语义保真离线演练")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("plan")
    freeze_command = commands.add_parser("freeze")
    freeze_command.add_argument("--output", type=Path, default=FREEZE_PATH)
    offline_command = commands.add_parser("offline")
    offline_command.add_argument("--freeze", type=Path, default=FREEZE_PATH)
    report_command = commands.add_parser("report")
    report_command.add_argument("--freeze", type=Path, default=FREEZE_PATH)
    report_command.add_argument(
        "--output",
        type=Path,
        default=ARTIFACTS / "offline-rehearsal-v1.json",
    )
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            print(json.dumps(development_plan(), ensure_ascii=False, indent=2))
            return 0
        if args.command == "freeze":
            write_new(args.output, create_freeze())
            print(f"v22 冻结完成：{args.output}")
            return 0
        record = load_freeze(args.freeze)
        report = run_offline(record["cases"])
        if args.command == "report":
            write_new(args.output, report)
            print(f"v22 离线演练记录：{args.output}")
            return 0 if report["accepted"] == report["total"] else 1
        print(
            f"v22 离线演练 {report['accepted']}/{report['total']}，"
            "真实模型调用 0"
        )
        return 0 if report["accepted"] == report["total"] else 1
    except (FileExistsError, OfflineDevelopmentError) as error:
        print(
            json.dumps(
                {"ok": False, "code": getattr(error, "code", "OUTPUT_EXISTS")},
                ensure_ascii=False,
            )
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "FREEZE_FORMAT",
    "FREEZE_PATH",
    "OfflineDevelopmentError",
    "REPORT_FORMAT",
    "create_freeze",
    "development_plan",
    "load_freeze",
    "run_offline",
    "source_hashes",
    "verify_freeze",
    "write_new",
]
