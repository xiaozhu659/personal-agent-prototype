"""Offline counterfactual branches with immutable parent lineage.

The formal v65 archive stays read-only. A branch copies the synthetic actor
state at the proposal checkpoint, changes one public simulation condition,
and runs the frozen v65 four-port fixture path again. This module never loads
a credential or opens a network connection.
"""

from __future__ import annotations

from contextlib import closing
from copy import deepcopy
from dataclasses import asdict, replace
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import sys
import tempfile
import threading
from typing import Any


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
PROJECT = HERE.parents[3]
V43 = RELATIONSHIP / "v43"
for directory in (
    RELATIONSHIP,
    RELATIONSHIP / "v65",
    V43,
    RELATIONSHIP / "v33",
    RELATIONSHIP / "v34",
    RELATIONSHIP / "v35",
    RELATIONSHIP / "v41",
    RELATIONSHIP / "v42",
    RELATIONSHIP / "v46",
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from v65 import run_v65  # noqa: E402
from v65.evidence_vault import canonical_sha256  # noqa: E402
from v65.live_archive import LiveArchive  # noqa: E402
from v65.live_case import validate_live_case  # noqa: E402
from v65.targeted_case_v65 import (  # noqa: E402
    PUBLIC_CONDITION,
    TARGET_CASE_ID,
    build_targeted_cases,
)


PARENT_CASE_ID = "V65LIVE-COND"
CHECKPOINT_ID = "before:life-entry-0002"
CHECKPOINT_LABEL = "第1天 19:00，林乔提议之前"
EXPECTED_PARENT_ARTIFACT_SHA256 = (
    "797e3cdd8cdead382429315893b373129768c781c51702646fceb2e2a7fe93b4"
)
SAMPLE_CONDITION = (
    "共享提醒板只记录双方已经同意公开的复习备忘，"
    "不把任何人的私人安排写上去。"
)
BRANCH_SCHEMA = "relationship-fitting-room-v67-offline-counterfactual-branch-v1"
STORE_SCHEMA = "relationship-fitting-room-v67-branch-store-v1"
INTEGRITY_SCHEMA = "relationship-fitting-room-v67-branch-integrity-v1"
MAX_CONDITION_LENGTH = 240
MIN_CONDITION_LENGTH = 8
BRANCH_ID = re.compile(r"^V67BR-[A-F0-9]{12}$")
_RUN_LOCK = threading.RLock()


class BranchError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def default_parent_database_path() -> Path:
    local = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME")
    base = Path(local) if local else Path.home() / ".local" / "share"
    return base / "DormAgent" / "relationship-fitting-room-v43.sqlite3"


def default_branch_database_path() -> Path:
    local = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME")
    base = Path(local) if local else Path.home() / ".local" / "share"
    return base / "DormAgent" / "relationship-fitting-room-v67-branches.sqlite3"


def _seal(record: dict[str, Any]) -> str:
    material = deepcopy(record)
    material.pop("artifact_sha256", None)
    digest = canonical_sha256(material)
    record["artifact_sha256"] = digest
    return digest


def _encoded(record: dict[str, Any]) -> str:
    return json.dumps(
        record,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def validate_new_condition(value: object) -> str:
    if not isinstance(value, str):
        raise BranchError(
            "新的公开条件必须是文字",
            code="BRANCH_CONDITION_INVALID",
        )
    checked = value.strip()
    if not MIN_CONDITION_LENGTH <= len(checked) <= MAX_CONDITION_LENGTH:
        raise BranchError(
            f"新的公开条件必须在 {MIN_CONDITION_LENGTH} 至 "
            f"{MAX_CONDITION_LENGTH} 字之间",
            code="BRANCH_CONDITION_LENGTH_INVALID",
        )
    if any(ord(char) < 32 and char not in "\n\t" for char in checked):
        raise BranchError(
            "新的公开条件含控制字符",
            code="BRANCH_CONDITION_INVALID",
        )
    if checked == PUBLIC_CONDITION:
        raise BranchError(
            "新的公开条件与父案例相同，没有形成分支修改",
            code="BRANCH_CONDITION_UNCHANGED",
        )
    return checked


def _modified_target_case(condition: str) -> Any:
    original = build_targeted_cases()[0]
    if original.case_id != TARGET_CASE_ID or len(original.events) != 1:
        raise BranchError(
            "v65 检查点源案例结构漂移",
            code="BRANCH_PARENT_SOURCE_DRIFT",
        )
    event = original.events[0]
    scenario = replace(event.scenario, public_brief=condition)
    changed_event = replace(event, scenario=scenario)
    return replace(original, events=(changed_event,))


def _public_timeline(case: dict[str, Any]) -> list[dict[str, Any]]:
    projected: list[dict[str, Any]] = []
    for entry in case.get("timeline", []):
        public = entry.get("public_presentation", {})
        projected.append({
            "sequence": entry["sequence"],
            "entry_id": entry["entry_id"],
            "time_label": entry["time_label"],
            "day": entry["day"],
            "minute": entry["minute"],
            "channel": entry["channel"],
            "source_kind": entry.get("source_kind"),
            "event_id": entry.get("event_id"),
            "decision_id": entry.get("decision_id"),
            "speaker_id": public.get("speaker_id"),
            "speaker_name": public.get("speaker_name"),
            "title": public.get("title"),
            "text": public.get("text", ""),
            "labels": list(public.get("labels") or []),
        })
    return projected


def _conditions_from_dialogue(entry: dict[str, Any]) -> list[str]:
    try:
        terms = (
            entry["owner_detail"]["source_entry"]["detail"]["terms"]
        )
    except (KeyError, TypeError):
        return []
    if not isinstance(terms, dict):
        return []
    values = terms.get("conditions")
    return [
        item for item in values or [] if isinstance(item, str)
    ]


def _actions_from_timeline(case: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for entry in case.get("timeline", []):
        if entry.get("channel") != "dialogue":
            continue
        try:
            source = entry["owner_detail"]["source_entry"]
            detail = source["detail"]
        except (KeyError, TypeError):
            continue
        terms = detail.get("terms") if isinstance(detail, dict) else None
        result.append({
            "decision_id": entry.get("decision_id"),
            "actor_id": (entry.get("actor") or {}).get("id"),
            "speaker_name": entry["public_presentation"].get(
                "speaker_name"
            ),
            "action": source.get("action"),
            "text": entry["public_presentation"].get("text", ""),
            "conditions": deepcopy((terms or {}).get("conditions") or []),
            "effects": deepcopy((terms or {}).get("effects") or []),
            "resource": (terms or {}).get("resource"),
            "start_minute": (terms or {}).get("start_minute"),
            "end_minute": (terms or {}).get("end_minute"),
        })
    return result


def _arrangement_view(outcomes: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for item in outcomes.get("arrangements", []):
        terms = item.get("terms") or {}
        result.append({
            "arrangement_id": item.get("arrangement_id"),
            "status": item.get("status"),
            "resource": terms.get("resource"),
            "start_minute": terms.get("start_minute"),
            "end_minute": terms.get("end_minute"),
            "effects": deepcopy(terms.get("effects") or []),
            "conditions": deepcopy(terms.get("conditions") or []),
            "scope": terms.get("scope"),
            "human_confirmed": item.get("human_confirmed"),
        })
    return result


def _checkpoint_capsule(
    *,
    original_case: Any,
    parent_timeline: list[dict[str, Any]],
) -> dict[str, Any]:
    prefix = [
        item for item in parent_timeline
        if item["sequence"] < 2
    ]
    if len(prefix) != 1 or prefix[0]["entry_id"] != "life-entry-0001":
        raise BranchError(
            "父案例的提议前检查点不唯一",
            code="BRANCH_CHECKPOINT_INVALID",
        )
    state_material = {
        "source": asdict(original_case),
        "public_prefix": deepcopy(prefix),
        "copied_arrangements": [],
    }
    return {
        "checkpoint_id": CHECKPOINT_ID,
        "label": CHECKPOINT_LABEL,
        "public_entry_count": len(prefix),
        "private_actor_count": len(original_case.participant_order),
        "copied_arrangements": 0,
        "state_capsule_sha256": canonical_sha256(state_material),
        "state_capsule_persisted_in_plaintext": False,
    }


class BranchStore:
    """Append-only local store separate from the formal simulation archive."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(
            path or default_branch_database_path()
        ).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            self.path,
            timeout=5.0,
            isolation_level=None,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA synchronous = FULL")
        return connection

    def _initialize(self) -> None:
        with self._lock, closing(self._connect()) as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS v67_branches (
                    branch_id TEXT PRIMARY KEY,
                    record_hash TEXT NOT NULL,
                    artifact_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS v67_branches_created
                    ON v67_branches(created_at DESC);
                CREATE TRIGGER IF NOT EXISTS v67_branches_no_update
                BEFORE UPDATE ON v67_branches
                BEGIN
                    SELECT RAISE(ABORT, 'v67 branches are append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS v67_branches_no_delete
                BEFORE DELETE ON v67_branches
                BEGIN
                    SELECT RAISE(ABORT, 'v67 branches are append-only');
                END;
                """
            )

    def append(self, record: dict[str, Any]) -> dict[str, Any]:
        checked = deepcopy(record)
        if checked.get("schema") != BRANCH_SCHEMA:
            raise BranchError(
                "分支记录结构无效",
                code="BRANCH_RECORD_INVALID",
            )
        stored_digest = checked.get("artifact_sha256")
        material = deepcopy(checked)
        material.pop("artifact_sha256", None)
        if stored_digest != canonical_sha256(material):
            raise BranchError(
                "分支记录摘要无效",
                code="BRANCH_RECORD_INVALID",
            )
        encoded = _encoded(checked)
        digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        branch_id = checked.get("branch_id")
        if not isinstance(branch_id, str) or not BRANCH_ID.fullmatch(branch_id):
            raise BranchError(
                "分支编号无效",
                code="BRANCH_RECORD_INVALID",
            )
        with self._lock, closing(self._connect()) as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")
                if connection.execute(
                    "SELECT 1 FROM v67_branches WHERE branch_id = ?",
                    (branch_id,),
                ).fetchone():
                    raise BranchError(
                        "分支已存在，不覆盖、不重复写入",
                        code="BRANCH_EXISTS",
                    )
                connection.execute(
                    "INSERT INTO v67_branches("
                    "branch_id, record_hash, artifact_json, created_at"
                    ") VALUES (?, ?, ?, ?)",
                    (
                        branch_id,
                        digest,
                        encoded,
                        checked["created_at"],
                    ),
                )
                connection.execute("COMMIT")
            except BaseException:
                try:
                    connection.execute("ROLLBACK")
                except sqlite3.DatabaseError:
                    pass
                raise
        return {
            "branch_id": branch_id,
            "record_hash": digest,
            "artifact_sha256": checked["artifact_sha256"],
        }

    def list(self) -> list[dict[str, Any]]:
        with self._lock, closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT branch_id, record_hash, artifact_json, created_at "
                "FROM v67_branches ORDER BY created_at DESC, branch_id DESC"
            ).fetchall()
        records: list[dict[str, Any]] = []
        for row in rows:
            record = self._decode(row)
            records.append({
                "branch_id": record["branch_id"],
                "created_at": record["created_at"],
                "parent_case_id": record["parent"]["case_id"],
                "checkpoint_id": record["parent"]["checkpoint"][
                    "checkpoint_id"
                ],
                "before": record["change"]["before"],
                "after": record["change"]["after"],
                "execution_kind": record["execution"]["kind"],
                "real_model_output": False,
                "artifact_sha256": record["artifact_sha256"],
                "record_hash": row["record_hash"],
            })
        return records

    def _decode(self, row: sqlite3.Row) -> dict[str, Any]:
        try:
            record = json.loads(row["artifact_json"])
        except Exception:
            raise BranchError(
                "分支记录无法读取",
                code="BRANCH_TAMPERED",
            ) from None
        encoded_digest = hashlib.sha256(
            row["artifact_json"].encode("utf-8")
        ).hexdigest()
        if encoded_digest != row["record_hash"]:
            raise BranchError(
                "分支记录字节摘要不符",
                code="BRANCH_TAMPERED",
            )
        if not isinstance(record, dict):
            raise BranchError(
                "分支记录不是对象",
                code="BRANCH_TAMPERED",
            )
        material = deepcopy(record)
        stored = material.pop("artifact_sha256", None)
        if (
            record.get("schema") != BRANCH_SCHEMA
            or stored != canonical_sha256(material)
            or record.get("branch_id") != row["branch_id"]
        ):
            raise BranchError(
                "分支内容摘要不符",
                code="BRANCH_TAMPERED",
            )
        return record

    def load(self, branch_id: str) -> dict[str, Any]:
        if not isinstance(branch_id, str) or not BRANCH_ID.fullmatch(branch_id):
            raise BranchError(
                "分支编号无效",
                code="BRANCH_ID_INVALID",
            )
        with self._lock, closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT branch_id, record_hash, artifact_json, created_at "
                "FROM v67_branches WHERE branch_id = ?",
                (branch_id,),
            ).fetchone()
        if row is None:
            raise BranchError(
                "找不到这个分支",
                code="BRANCH_NOT_FOUND",
            )
        return self._decode(row)

    def integrity(self) -> dict[str, Any]:
        with self._lock, closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT branch_id, record_hash, artifact_json, created_at "
                "FROM v67_branches ORDER BY created_at, branch_id"
            ).fetchall()
        for row in rows:
            self._decode(row)
        return {
            "schema": INTEGRITY_SCHEMA,
            "status": "ok",
            "branch_count": len(rows),
            "append_only": True,
            "parent_archive_writable": False,
            "real_model_calls": 0,
        }


class BranchRuntime:
    """Read the formal parent archive and append only to a separate store."""

    def __init__(
        self,
        parent_database_path: str | Path | None = None,
        branch_database_path: str | Path | None = None,
        *,
        parent_case: dict[str, Any] | None = None,
        expected_parent_artifact_sha256: str | None = None,
        require_real_parent: bool = True,
    ) -> None:
        self.parent_database_path = Path(
            parent_database_path or default_parent_database_path()
        ).expanduser().resolve()
        self.store = BranchStore(branch_database_path)
        try:
            if parent_case is None:
                archive = LiveArchive(
                    self.parent_database_path,
                    create_if_missing=False,
                )
                self._parent_case = archive.load_case(PARENT_CASE_ID)
            else:
                self._parent_case = deepcopy(parent_case)
                validate_live_case(self._parent_case)
        except BranchError:
            raise
        except Exception as error:
            raise BranchError(
                "无法读取已封存的 v65 父案例",
                code="BRANCH_PARENT_UNAVAILABLE",
            ) from error
        if self._parent_case.get("case_id") != PARENT_CASE_ID:
            raise BranchError(
                "v67 只绑定 V65LIVE-COND 父案例",
                code="BRANCH_PARENT_BINDING_INVALID",
            )
        actual_digest = self._parent_case.get("artifact_sha256")
        expected_digest = (
            expected_parent_artifact_sha256
            or EXPECTED_PARENT_ARTIFACT_SHA256
        )
        if actual_digest != expected_digest:
            raise BranchError(
                "父案例摘要漂移，拒绝从变化的内容建立分支",
                code="BRANCH_PARENT_DRIFT",
            )
        if (
            require_real_parent
            and self._parent_case.get("provenance", {}).get(
                "real_model_output"
            ) is not True
        ):
            raise BranchError(
                "该父案例不是已封存的真实模型案例",
                code="BRANCH_PARENT_NOT_REAL_MODEL",
            )
        self._parent_timeline = _public_timeline(self._parent_case)
        source_case = build_targeted_cases()[0]
        self._checkpoint = _checkpoint_capsule(
            original_case=source_case,
            parent_timeline=self._parent_timeline,
        )
        self._check_parent_condition()

    def _check_parent_condition(self) -> None:
        dialogue = [
            entry for entry in self._parent_case.get("timeline", [])
            if entry.get("channel") == "dialogue"
        ]
        if not dialogue:
            raise BranchError(
                "父案例缺少可比较的公开决定",
                code="BRANCH_PARENT_BINDING_INVALID",
            )
        conditions = _conditions_from_dialogue(dialogue[0])
        if conditions != [PUBLIC_CONDITION]:
            raise BranchError(
                "父案例的原始公开条件与冻结输入不一致",
                code="BRANCH_PARENT_DRIFT",
            )

    @property
    def parent(self) -> dict[str, Any]:
        arrangements = _arrangement_view(self._parent_case["outcomes"])
        return {
            "case_id": PARENT_CASE_ID,
            "title": self._parent_case["title"],
            "artifact_sha256": self._parent_case["artifact_sha256"],
            "real_model_output": bool(
                self._parent_case.get("provenance", {}).get(
                    "real_model_output"
                )
            ),
            "manual_review_required": True,
            "review_model_independence": False,
            "original_condition": PUBLIC_CONDITION,
            "actions": _actions_from_timeline(self._parent_case),
            "arrangements": arrangements,
            "timeline": deepcopy(self._parent_timeline),
            "counts": deepcopy(self._parent_case["counts"]),
            "provenance": {
                "kind": "sealed_v65_real_model_parent",
                "model_id": self._parent_case["provenance"].get("model_id"),
                "run_id": self._parent_case["provenance"].get("run_id"),
                "external_model_calls": self._parent_case[
                    "external_model_calls"
                ],
            },
        }

    def _run_fixture_branch(
        self,
        condition: str,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        target = _modified_target_case(condition)
        original_state = {
            actor_id: asdict(state)
            for actor_id, state in (
                build_targeted_cases()[0].events[0].states.items()
            )
        }
        changed_state = {
            actor_id: asdict(state)
            for actor_id, state in target.events[0].states.items()
        }
        if original_state != changed_state:
            raise BranchError(
                "条件修改意外改变了人物私人状态",
                code="BRANCH_STATE_COPY_DRIFT",
            )
        original_selector = run_v65._selected_case
        original_condition = run_v65.PUBLIC_CONDITION
        with _RUN_LOCK:
            try:
                run_v65._selected_case = (
                    lambda source_case_id=run_v65.SOURCE_CASE_ID: target
                )
                run_v65.PUBLIC_CONDITION = condition
                with tempfile.TemporaryDirectory(
                    prefix="v67-counterfactual-"
                ) as temp:
                    result = run_v65.run_injected_rehearsal(
                        Path(temp),
                        database_path=Path(temp) / "branch-rehearsal.sqlite3",
                    )
            except BranchError:
                raise
            except Exception as error:
                raise BranchError(
                    "离线子分支运行失败关闭",
                    code=(
                        getattr(error, "code", "")
                        or "BRANCH_FIXTURE_RUN_FAILED"
                    ),
                ) from error
            finally:
                run_v65._selected_case = original_selector
                run_v65.PUBLIC_CONDITION = original_condition
        report = deepcopy(result.report)
        case = deepcopy(result.case)
        if case is None or report.get("fatal_code"):
            raise BranchError(
                "离线子分支没有形成完整案例",
                code="BRANCH_FIXTURE_RUN_FAILED",
            )
        if (
            report.get("status") != "archived"
            or report.get("transport_mode") != "injected_test_transport"
            or report.get("real_model_output") is not False
        ):
            raise BranchError(
                "离线子分支证据边界无效",
                code="BRANCH_FIXTURE_EVIDENCE_INVALID",
            )
        actions = _actions_from_timeline(case)
        if len(actions) < 2 or actions[0].get("action") != "propose":
            raise BranchError(
                "离线子分支没有形成新的提议与回应",
                code="BRANCH_NEW_RUN_MISSING",
            )
        proposal_conditions = actions[0].get("conditions")
        arrangements = _arrangement_view(case["outcomes"])
        if (
            proposal_conditions != [condition]
            or not arrangements
            or arrangements[0].get("conditions") != [condition]
            or condition not in actions[0].get("text", "")
        ):
            raise BranchError(
                "新条件没有贯通新轨迹与最终安排",
                code="BRANCH_CONDITION_FIDELITY_INVALID",
            )
        return report, case

    def create_branch(
        self,
        new_condition: object,
        *,
        user_supplied: bool = False,
    ) -> dict[str, Any]:
        if type(user_supplied) is not bool:
            raise BranchError(
                "分支条件来源标记必须是布尔值",
                code="BRANCH_CONDITION_SOURCE_INVALID",
            )
        condition = validate_new_condition(new_condition)
        report, case = self._run_fixture_branch(condition)
        branch_id = "V67BR-" + secrets.token_hex(6).upper()
        created_at = utc_now()
        actions = _actions_from_timeline(case)
        arrangements = _arrangement_view(case["outcomes"])
        parent_actions = _actions_from_timeline(self._parent_case)
        child_bubble_changed = (
            actions[0]["text"] != parent_actions[0]["text"]
        )
        child_terms_changed = (
            arrangements[0]["conditions"]
            != _arrangement_view(self._parent_case["outcomes"])[0][
                "conditions"
            ]
        )
        record: dict[str, Any] = {
            "schema": BRANCH_SCHEMA,
            "branch_id": branch_id,
            "created_at": created_at,
            "simulation_only": True,
            "human_confirmed": False,
            "parent": {
                "case_id": PARENT_CASE_ID,
                "artifact_sha256": self._parent_case["artifact_sha256"],
                "checkpoint": deepcopy(self._checkpoint),
                "parent_remains_immutable": True,
            },
            "change": {
                "scope": "public_simulation_condition",
                "actor": (
                    "human_operator"
                    if user_supplied
                    else "offline_example_file"
                ),
                "user_supplied": user_supplied,
                "before": PUBLIC_CONDITION,
                "after": condition,
                "other_inputs_changed": False,
                "private_state_identical": True,
            },
            "lineage": {
                "parent_case_id": PARENT_CASE_ID,
                "parent_artifact_sha256": self._parent_case[
                    "artifact_sha256"
                ],
                "checkpoint_id": CHECKPOINT_ID,
                "child_branch_id": branch_id,
                "relation": "counterfactual_child",
            },
            "execution": {
                "kind": "v65_injected_transport_fixture_branch",
                "label": "离线假运输复跑，不是真实模型输出",
                "real_model_output": False,
                "real_model_calls": 0,
                "fixture_requests_reported": report[
                    "underlying_external_model_calls"
                ],
                "accepted_decisions": report["accepted_decisions"],
                "accepted_expressions": report["accepted_expressions"],
                "automatic_retry": False,
                "manual_review_required": True,
                "model_id_for_fixture_protocol": report[
                    "ports"
                ]["decision_generator"]["model_id"],
            },
            "timeline": _public_timeline(case),
            "actions": actions,
            "outcomes": {
                "arrangements": arrangements,
                "open_items": deepcopy(case["outcomes"].get("open_items", [])),
                "pending_human": deepcopy(
                    case["outcomes"].get("pending_human", [])
                ),
            },
            "comparison": {
                "condition_changed": True,
                "first_bubble_changed": child_bubble_changed,
                "accepted_terms_changed": child_terms_changed,
                "same_actor_order": True,
                "outcome_was_not_prescribed": True,
            },
            "counts": deepcopy(case["counts"]),
        }
        _seal(record)
        receipt = self.store.append(record)
        return {
            "record": record,
            "receipt": receipt,
        }

    def state(self) -> dict[str, Any]:
        branches = self.store.list()
        return {
            "schema": STORE_SCHEMA,
            "status": "ready",
            "parent": self.parent,
            "branches": branches,
            "branch_count": len(branches),
            "latest_branch_id": (
                branches[0]["branch_id"] if branches else None
            ),
            "local_only": True,
            "parent_archive_writable": False,
            "branch_store_append_only": True,
            "real_model_calls_this_operation": 0,
        }

    def branch(self, branch_id: str) -> dict[str, Any]:
        return self.store.load(branch_id)

    def integrity(self) -> dict[str, Any]:
        store = self.store.integrity()
        return {
            "ok": store["status"] == "ok",
            "integrity": {
                **store,
                "parent_case_id": PARENT_CASE_ID,
                "parent_artifact_sha256": self._parent_case[
                    "artifact_sha256"
                ],
                "parent_archive_writable": False,
            },
        }

    def health(self) -> dict[str, Any]:
        branches = self.store.integrity()
        return {
            "ok": True,
            "service": "relationship-fitting-room-v67-counterfactual-branch",
            "workbench_revision": "v67-counterfactual-branch-offline-v1",
            "status": "ready",
            "local_only": True,
            "parent_case_id": PARENT_CASE_ID,
            "parent_real_model_output": True,
            "parent_archive_read_only": True,
            "branch_store_append_only": True,
            "branch_count": branches["branch_count"],
            "new_branch_execution_kind": "injected_transport_fixture",
            "new_branch_real_model_output": False,
            "real_model_calls_this_operation": 0,
            "api_key_access": False,
            "network_access": False,
            "automatic_retry": False,
        }


__all__ = [
    "BRANCH_SCHEMA",
    "BranchError",
    "BranchRuntime",
    "BranchStore",
    "CHECKPOINT_ID",
    "MAX_CONDITION_LENGTH",
    "PARENT_CASE_ID",
    "SAMPLE_CONDITION",
    "default_branch_database_path",
    "default_parent_database_path",
    "validate_new_condition",
]
