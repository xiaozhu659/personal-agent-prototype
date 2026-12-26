"""Read-only independent reload of the sole real v69 counterfactual case."""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import sys
import threading
from typing import Any, Iterator


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
if str(RELATIONSHIP) not in sys.path:
    sys.path.insert(0, str(RELATIONSHIP))

# Import v69 first so the v65 module graph is loaded in the same order used by
# the already frozen runner. This import performs no credential or network IO.
from v69 import runner as v69_runner  # noqa: E402
from v65.evidence_vault import LiveEvidenceVault, canonical_sha256  # noqa: E402
from v65 import live_case as v65_live_case  # noqa: E402
from v65.live_archive import LiveArchive  # noqa: E402


CASE_ID = "V69LIVE-BRANCH-2526DD4C4EDC"
BRANCH_ID = "V67BR-2526DD4C4EDC"
SOURCE_CASE_ID = "V65COND"
RUN_NAME = "v69-counterfactual-branch-2526dd4c4edc"
RUN_ID = "d350dc5ebe9ed69c7010c7846e0cb9f9"

CASE_ARTIFACT_SHA256 = (
    "9ddb699ed35f7e06cf43015c7b6de17c775702288e7429fda143be1485c65455"
)
ARCHIVE_RECORD_HASH = (
    "233a8d65b69181a29fdcbb3674a2b6012d7e3f852e43aafde81e1fecde6918cb"
)
ARCHIVE_CHAIN_HEAD = (
    "c82cbe20fd3ff0aa05a2698813b39deeeb1787ce61258531ef48788589f8ec0a"
)
ARCHIVE_DATABASE_SHA256 = (
    "daf79d19775056c9068c85498dc417679dcb362539b80fe274a929a9e0e7560b"
)
V69_REPORT_FILE_SHA256 = (
    "67190759c7b3321cd27501795e2035d23fb573ea206b39bd9a60e97134ef5f8d"
)
V69_REPORT_INTERNAL_SHA256 = (
    "346ce5c13055851ecba74e5c53c4a5ccd3327d339907dcff0e49ee025da44757"
)
V65_REPORT_FILE_SHA256 = (
    "4f801d8ecb29dda924413bfc4774f4d6ee1cde0b0c117479bf3f48e97aa31f8f"
)
EVIDENCE_FILE_SHA256 = (
    "92ff00ab0065a074f9341efbf30328d3081e2920bf280841450ed7a4294407c9"
)
EVIDENCE_PAYLOAD_SHA256 = (
    "fc1f9012db86bdc1e921c452b65fb778ec2e1af9cc03d2b55127c2a986aff9cd"
)
DERIVED_FREEZE_FILE_SHA256 = (
    "0fe446880ccfaadd8c29533b72d16c77b91046c67c4acfbf6174c0105b66e233"
)
DERIVED_FREEZE_INTERNAL_SHA256 = (
    "755cb7425a1695e71b39f395574272d2b8985e642d75bac852d9f1d505089f92"
)

LEDGER_EXPECTATIONS = {
    "v69_decision_generation_budget_ledger.json": {
        "sha256": "83a63544d8921c4abcb57cd85c3f6ba62331af5b1045d8e97986e9efa08abcc4",
        "spent_cny": "0.041871",
        "calls": 2,
    },
    "v69_decision_reviewer_budget_ledger.json": {
        "sha256": "bb7b4d8c152ad895f6a8b5eed299788ad9afbd6e7da1e1c1b3233f51602be785",
        "spent_cny": "0.017796",
        "calls": 2,
    },
    "v69_expression_generation_budget_ledger.json": {
        "sha256": "25b4f8c02666a1cd2bfac0ff29ab6f6574cf67f7b8ce518f116a532e901821f7",
        "spent_cny": "0.004512",
        "calls": 2,
    },
    "v69_expression_reviewer_budget_ledger.json": {
        "sha256": "03988f213f06d70b34342f54cfb027642ab22de85e84aedc0a2795a38db2fb87",
        "spent_cny": "0.011142",
        "calls": 2,
    },
}
TOTAL_SETTLED_CNY = "0.075321"

FREEZE_SCHEMA = "relationship-fitting-room-v70-read-only-reload-freeze-v1"
INSPECTION_SCHEMA = "relationship-fitting-room-v70-real-run-inspection-v1"
_MAPPING_LOCK = threading.RLock()


class ReadError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _local_root() -> Path:
    local = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME")
    base = Path(local) if local else Path.home() / ".local" / "share"
    return base / "DormAgent"


def default_run_dir() -> Path:
    return _local_root() / "development" / RUN_NAME / "run-1"


def default_archive_path() -> Path:
    return _local_root() / "relationship-fitting-room-v69-live-branches.sqlite3"


def _read_json(path: Path, *, code: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as error:
        raise ReadError(f"无法读取 {path.name}", code=code) from error


def verify_run_files(run_dir: Path | None = None) -> dict[str, Any]:
    resolved = (
        Path(run_dir).expanduser().resolve()
        if run_dir is not None
        else default_run_dir().resolve()
    )
    expected_files = {
        "v69-report-v1.json": V69_REPORT_FILE_SHA256,
        "live-report-v1.json": V65_REPORT_FILE_SHA256,
        "live-evidence-v1.dpapi": EVIDENCE_FILE_SHA256,
        "v69-derived-v65-freeze-v1.json": DERIVED_FREEZE_FILE_SHA256,
    }
    actual: dict[str, str] = {}
    for name, expected in expected_files.items():
        path = resolved / name
        if not path.is_file():
            raise ReadError(f"缺少真实运行证据：{name}", code="RUN_EVIDENCE_MISSING")
        digest = _file_sha256(path)
        if digest != expected:
            raise ReadError(
                f"真实运行证据已变化：{name}",
                code="RUN_EVIDENCE_DRIFT",
            )
        actual[name] = digest

    v69_report = _read_json(
        resolved / "v69-report-v1.json",
        code="RUN_REPORT_INVALID",
    )
    material = deepcopy(v69_report)
    stored_report = material.pop("report_sha256", None)
    if (
        stored_report != V69_REPORT_INTERNAL_SHA256
        or canonical_sha256(material) != stored_report
        or v69_report.get("status") != "archived"
        or v69_report.get("fatal_code") != ""
        or v69_report.get("transport_mode") != "real_network"
        or v69_report.get("real_model_output") is not True
        or v69_report.get("real_authorization_granted") is not True
        or v69_report.get("saved_key_read") is not True
        or v69_report.get("case_artifact_sha256") != CASE_ARTIFACT_SHA256
        or v69_report.get("branch", {}).get("branch_id") != BRANCH_ID
    ):
        raise ReadError("v69 真实报告摘要或边界无效", code="RUN_REPORT_DRIFT")

    live_report = _read_json(
        resolved / "live-report-v1.json",
        code="RUN_REPORT_INVALID",
    )
    if (
        live_report.get("status") != "archived"
        or live_report.get("fatal_code") != ""
        or live_report.get("transport_mode") != "real_network"
        or live_report.get("real_model_output") is not True
        or live_report.get("accepted_decisions") != 2
        or live_report.get("accepted_expressions") != 2
        or live_report.get("underlying_external_model_calls") != 8
        or live_report.get("case_artifact_sha256") != CASE_ARTIFACT_SHA256
        or live_report.get("evidence", {}).get("record_count") != 8
        or live_report.get("evidence", {}).get("omitted_response_count") != 0
        or live_report.get("evidence", {}).get("reloaded_verified") is not True
        or live_report.get("evidence", {}).get("file_sha256")
        != EVIDENCE_FILE_SHA256
        or live_report.get("evidence", {}).get("payload_sha256")
        != EVIDENCE_PAYLOAD_SHA256
    ):
        raise ReadError("底层真实运行报告无效", code="RUN_REPORT_DRIFT")

    derived = _read_json(
        resolved / "v69-derived-v65-freeze-v1.json",
        code="DERIVED_FREEZE_INVALID",
    )
    derived_material = deepcopy(derived)
    derived_stored = derived_material.pop("freeze_sha256", None)
    if (
        derived_stored != DERIVED_FREEZE_INTERNAL_SHA256
        or canonical_sha256(derived_material) != derived_stored
        or derived.get("plan", {}).get("archived_case_id") != CASE_ID
    ):
        raise ReadError("派生 v65 冻结无效", code="DERIVED_FREEZE_INVALID")

    vault = LiveEvidenceVault(resolved / "live-evidence-v1.dpapi")
    try:
        payload = vault.load()
    except Exception as error:
        raise ReadError("DPAPI 真实证据重载失败", code="EVIDENCE_RELOAD_FAILED") from error
    records = payload.get("records", [])
    if (
        payload.get("run_id") != RUN_ID
        or len(records) != 8
        or canonical_sha256(payload) != EVIDENCE_PAYLOAD_SHA256
    ):
        raise ReadError("DPAPI 证据载荷不符", code="EVIDENCE_RELOAD_DRIFT")

    return {
        "ok": True,
        "run_dir": str(resolved),
        "run_id": RUN_ID,
        "files": actual,
        "v69_report_sha256": stored_report,
        "evidence_records": 8,
        "evidence_reloaded": True,
        "plaintext_exported": False,
    }


def verify_ledgers(root: Path | None = None) -> dict[str, Any]:
    resolved = (
        Path(root).expanduser().resolve()
        if root is not None
        else _local_root().resolve()
    )
    details: dict[str, Any] = {}
    total = Decimal("0")
    calls = 0
    for name, expected in LEDGER_EXPECTATIONS.items():
        path = resolved / name
        if not path.is_file():
            raise ReadError(f"缺少 v69 台账：{name}", code="LEDGER_MISSING")
        digest = _file_sha256(path)
        if digest != expected["sha256"]:
            raise ReadError(f"v69 台账已变化：{name}", code="LEDGER_DRIFT")
        ledger = _read_json(path, code="LEDGER_INVALID")
        spent = Decimal(str(ledger.get("spent_cny")))
        held = Decimal(str(ledger.get("reserved_cny")))
        entries = ledger.get("calls", [])
        if (
            spent != Decimal(expected["spent_cny"])
            or held != Decimal("0")
            or len(entries) != expected["calls"]
            or any(item.get("status") != "settled" for item in entries)
            or ledger.get("blocked") not in {"", None}
        ):
            raise ReadError(f"v69 台账结算无效：{name}", code="LEDGER_SETTLEMENT_DRIFT")
        total += spent
        calls += len(entries)
        details[name] = {
            "file_sha256": digest,
            "spent_cny": str(spent),
            "reserved_cny": str(held),
            "calls": len(entries),
            "all_settled": True,
        }
    if total != Decimal(TOTAL_SETTLED_CNY) or calls != 8:
        raise ReadError("v69 实际总费用或调用数不符", code="LEDGER_TOTAL_DRIFT")
    return {
        "ok": True,
        "root": str(resolved),
        "actual_settled_cny": str(total),
        "reserved_cny": "0.000000",
        "external_model_calls": calls,
        "ledgers": details,
    }


@contextmanager
def _v69_case_mapping() -> Iterator[None]:
    with _MAPPING_LOCK:
        original = v65_live_case.CASE_BINDINGS
        try:
            v65_live_case.CASE_BINDINGS = {
                **original,
                SOURCE_CASE_ID: CASE_ID,
            }
            yield
        finally:
            v65_live_case.CASE_BINDINGS = original


def load_case(database_path: Path | None = None) -> dict[str, Any]:
    path = (
        Path(database_path).expanduser().resolve()
        if database_path is not None
        else default_archive_path().resolve()
    )
    if not path.is_file():
        raise ReadError("v69 独立归档不存在", code="ARCHIVE_MISSING")
    before = _file_sha256(path)
    if before != ARCHIVE_DATABASE_SHA256:
        raise ReadError("v69 独立归档字节摘要不符", code="ARCHIVE_DRIFT")
    with _v69_case_mapping():
        archive = LiveArchive(path)
        case = archive.load_case(CASE_ID)
        integrity = archive.integrity_check()
    after = _file_sha256(path)
    if after != before:
        raise ReadError("只读重载意外改变了归档", code="ARCHIVE_CHANGED")
    if (
        integrity.get("status") != "ok"
        or integrity.get("case_count") != 1
        or integrity.get("audit_chain_head") != ARCHIVE_CHAIN_HEAD
        or case.get("artifact_sha256") != CASE_ARTIFACT_SHA256
        or case.get("case_id") != CASE_ID
        or case.get("source_case_id") != SOURCE_CASE_ID
        or case.get("real_model_output") is not True
        or case.get("external_model_calls") != 8
    ):
        raise ReadError("v69 归档内容或审计链无效", code="ARCHIVE_INVALID")
    return {
        "case": case,
        "integrity": integrity,
        "database_file_sha256": before,
        "record_hash": ARCHIVE_RECORD_HASH,
    }


def inspect_real_run(
    *,
    run_dir: Path | None = None,
    ledger_root: Path | None = None,
    database_path: Path | None = None,
) -> dict[str, Any]:
    context = v69_runner.verify_context(verify_release=True)
    files = verify_run_files(run_dir)
    ledgers = verify_ledgers(ledger_root)
    archive = load_case(database_path)
    case = archive["case"]
    condition = v69_runner.PUBLIC_CONDITION
    dialogue = [
        entry["public_presentation"]
        for entry in case["timeline"]
        if entry["channel"] == "dialogue"
    ]
    arrangements = case["outcomes"]["arrangements"]
    if (
        len(dialogue) != 2
        or condition not in dialogue[0]["text"]
        or dialogue[0]["speaker_name"] != "林乔"
        or dialogue[1]["speaker_name"] != "闻舟"
        or len(arrangements) != 1
        or arrangements[0]["terms"]["conditions"] != [condition]
        or arrangements[0]["terms"]["effects"] != ["simulation_reminder_board"]
        or arrangements[0]["terms"]["scope"] != "simulation_only"
        or arrangements[0]["human_confirmed"] is not False
        or case["outcomes"]["open_items"]
        or case["outcomes"]["pending_human"]
    ):
        raise ReadError("真实案例没有保持预期分支内容", code="CASE_CONTENT_DRIFT")
    value: dict[str, Any] = {
        "schema": INSPECTION_SCHEMA,
        "created_at": utc_now(),
        "runner_release": context["v69_release"],
        "run": files,
        "ledgers": ledgers,
        "archive": {
            "database_file_sha256": archive["database_file_sha256"],
            "record_hash": archive["record_hash"],
            "integrity": archive["integrity"],
            "case_artifact_sha256": case["artifact_sha256"],
        },
        "result": {
            "status": "archived",
            "case_id": CASE_ID,
            "real_model_output": True,
            "authorization_consumed": True,
            "automatic_retry_or_rerun_in_this_reader": False,
            "dialogue": deepcopy(dialogue),
            "arrangements": deepcopy(arrangements),
            "open_items": [],
            "pending_human": [],
            "actual_settled_cny": ledgers["actual_settled_cny"],
        },
    }
    value["inspection_sha256"] = canonical_sha256(value)
    return value


__all__ = [
    "ARCHIVE_DATABASE_SHA256",
    "CASE_ARTIFACT_SHA256",
    "CASE_ID",
    "FREEZE_SCHEMA",
    "INSPECTION_SCHEMA",
    "ReadError",
    "TOTAL_SETTLED_CNY",
    "default_archive_path",
    "default_run_dir",
    "inspect_real_run",
    "load_case",
    "verify_ledgers",
    "verify_run_files",
]
