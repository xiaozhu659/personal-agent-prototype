"""Compile one human-selected v67 branch into a non-executable proposal.

This module has no model client, credential loader, network transport, or
live command. It only proves that a sealed local branch is eligible for a
future separately authorized run and records the exact scope and budget that
such a decision would cover.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
if str(RELATIONSHIP) not in sys.path:
    sys.path.insert(0, str(RELATIONSHIP))

from v65 import run_v65  # noqa: E402
from v65.evidence_vault import canonical_sha256  # noqa: E402
from v65.targeted_case_v65 import PUBLIC_CONDITION  # noqa: E402
from v67.branch_runtime import (  # noqa: E402
    BranchError,
    BranchStore,
    CHECKPOINT_ID,
    EXPECTED_PARENT_ARTIFACT_SHA256,
    PARENT_CASE_ID,
    validate_new_condition,
)


V65_FREEZE_FILE_SHA256 = (
    "eeb5cdef30a99b0e63a9498f669b281f47b85d59f083ecc20379d690e2bb3e7d"
)
V65_FREEZE_INTERNAL_SHA256 = (
    "8042dcf67d6fb3bab8798e18b63ed0c08e3c5ed100f3802e3710790acd420b74"
)
V67_FREEZE_FILE_SHA256 = (
    "d9ee0422db56477957f3578d748d720f6ae408aad47afd3601be8f5b967f43b6"
)
V67_FREEZE_INTERNAL_SHA256 = (
    "2ccd20487c3d7830670dd64ac25e171f0279914e7ac288af6a43837d93fd74c8"
)
AUTHORIZATION_MARKER_RESERVED = (
    "V68_REAL_COUNTERFACTUAL_BRANCH_ONE_CASE"
)
PROPOSAL_SCHEMA = (
    "relationship-fitting-room-v68-branch-authorization-proposal-v1"
)
STATUS_SCHEMA = "relationship-fitting-room-v68-preparation-status-v1"
MODEL_ID = "deepseek-flash"


class PreparationError(RuntimeError):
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


def verify_v65_dependency(
    *,
    expected_file_sha256: str = V65_FREEZE_FILE_SHA256,
    expected_internal_sha256: str = V65_FREEZE_INTERNAL_SHA256,
) -> dict[str, Any]:
    freeze_path = RELATIONSHIP / "v65" / "artifacts" / (
        "development-freeze-v1.json"
    )
    try:
        actual_file_hash = _file_sha256(freeze_path)
        freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
    except Exception as error:
        raise PreparationError(
            "无法读取冻结的 v65 运行依赖",
            code="V65_RELEASE_UNAVAILABLE",
        ) from error
    if actual_file_hash != expected_file_sha256:
        raise PreparationError(
            "v65 冻结文件字节摘要已变化",
            code="V65_RELEASE_DRIFT",
        )
    if (
        not isinstance(freeze, dict)
        or freeze.get("freeze_sha256") != expected_internal_sha256
    ):
        raise PreparationError(
            "v65 冻结内部摘要不符",
            code="V65_RELEASE_DRIFT",
        )
    try:
        verified = run_v65.verify_freeze(freeze)
    except Exception as error:
        raise PreparationError(
            "v65 冻结源码或运行计划已变化",
            code="V65_RELEASE_DRIFT",
        ) from error
    if verified.get("ok") is not True:
        raise PreparationError(
            "v65 依赖校验未通过",
            code="V65_RELEASE_DRIFT",
        )
    return {
        "ok": True,
        "file_sha256": actual_file_hash,
        "freeze_sha256": verified["freeze_sha256"],
        "source_file_count": verified["source_file_count"],
    }


def verify_v67_release(
    *,
    v67_root: Path | None = None,
    expected_v65_file_sha256: str = V65_FREEZE_FILE_SHA256,
    expected_v65_internal_sha256: str = V65_FREEZE_INTERNAL_SHA256,
    expected_file_sha256: str = V67_FREEZE_FILE_SHA256,
    expected_internal_sha256: str = V67_FREEZE_INTERNAL_SHA256,
) -> dict[str, Any]:
    root = (
        Path(v67_root).expanduser().resolve()
        if v67_root is not None
        else (RELATIONSHIP / "v67").resolve()
    )
    freeze_path = root / "artifacts" / "development-freeze-v1.json"
    try:
        actual_file_hash = _file_sha256(freeze_path)
        freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
    except Exception as error:
        raise PreparationError(
            "无法读取冻结的 v67 分支版本",
            code="V67_RELEASE_UNAVAILABLE",
        ) from error
    if actual_file_hash != expected_file_sha256:
        raise PreparationError(
            "v67 冻结文件字节摘要已变化",
            code="V67_RELEASE_DRIFT",
        )
    if not isinstance(freeze, dict):
        raise PreparationError(
            "v67 冻结结构无效",
            code="V67_RELEASE_DRIFT",
        )
    material = deepcopy(freeze)
    stored_internal = material.pop("freeze_sha256", None)
    if (
        stored_internal != expected_internal_sha256
        or canonical_sha256(material) != stored_internal
    ):
        raise PreparationError(
            "v67 冻结内部摘要不符",
            code="V67_RELEASE_DRIFT",
        )
    v65 = verify_v65_dependency(
        expected_file_sha256=expected_v65_file_sha256,
        expected_internal_sha256=expected_v65_internal_sha256,
    )
    if (
        freeze.get("parent", {}).get("v65_freeze_file_sha256")
        != v65["file_sha256"]
    ):
        raise PreparationError(
            "v67 绑定的 v65 冻结与运行依赖不符",
            code="V67_RELEASE_DRIFT",
        )
    for relative, expected in freeze.get("source_hashes", {}).items():
        path = RELATIONSHIP / relative
        if not path.is_file() or _file_sha256(path) != expected:
            raise PreparationError(
                f"v67 冻结源码已变化：{relative}",
                code="V67_RELEASE_DRIFT",
            )
    for relative, expected in freeze.get("artifact_file_sha256", {}).items():
        path = root / relative
        if not path.is_file() or _file_sha256(path) != expected:
            raise PreparationError(
                f"v67 冻结产物已变化：{relative}",
                code="V67_RELEASE_DRIFT",
            )
    boundary = freeze.get("execution_boundary", {})
    if (
        boundary.get("real_model_output") is not False
        or boundary.get("real_model_calls") != 0
        or boundary.get("formal_archive_writable") is not False
        or freeze.get("real_authorization_granted") is not False
    ):
        raise PreparationError(
            "v67 冻结证据边界无效",
            code="V67_RELEASE_DRIFT",
        )
    return {
        "ok": True,
        "file_sha256": actual_file_hash,
        "freeze_sha256": stored_internal,
        "source_file_count": len(freeze.get("source_hashes", {})),
        "artifact_file_count": len(freeze.get("artifact_file_sha256", {})),
        "v65_dependency": v65,
    }


def _budget_plan() -> dict[str, Any]:
    base = run_v65.live_plan()
    return {
        "model_id": MODEL_ID,
        "planned_max_decisions": base["planned_max_decisions"],
        "planned_max_calls_by_port": deepcopy(
            base["planned_max_calls_by_port"]
        ),
        "max_external_model_calls": base["max_external_model_calls"],
        "request_byte_ceiling_each": base["request_byte_ceiling_each"],
        "conservative_reservation_per_request_cny": deepcopy(
            base["conservative_reservation_per_request_cny"]
        ),
        "conservative_reservation_by_port_cny": deepcopy(
            base["conservative_reservation_by_port_cny"]
        ),
        "combined_conservative_reservation_cny": base[
            "combined_conservative_reservation_cny"
        ],
        "program_hard_cap_cny": base["program_hard_cap_cny"],
        "automatic_retry_allowed": False,
        "repair_or_rewrite_allowed": False,
        "scope_expansion_allowed": False,
        "failure_closes_run": True,
        "not_actual_bill": True,
    }


class PreparationCompiler:
    """Default-strict compiler from a sealed branch to a non-live proposal."""

    def __init__(
        self,
        branch_database_path: str | Path | None = None,
        *,
        verify_release: bool = True,
        expected_parent_artifact_sha256: str = (
            EXPECTED_PARENT_ARTIFACT_SHA256
        ),
        v67_root: Path | None = None,
        expected_v67_file_sha256: str = V67_FREEZE_FILE_SHA256,
        expected_v67_internal_sha256: str = V67_FREEZE_INTERNAL_SHA256,
    ) -> None:
        self.store = BranchStore(branch_database_path)
        self.verify_release = verify_release
        self.expected_parent_artifact_sha256 = (
            expected_parent_artifact_sha256
        )
        self.v67_root = v67_root
        self.expected_v67_file_sha256 = expected_v67_file_sha256
        self.expected_v67_internal_sha256 = expected_v67_internal_sha256
        self._release: dict[str, Any] | None = None
        if verify_release:
            self._release = verify_v67_release(
                v67_root=v67_root,
                expected_file_sha256=expected_v67_file_sha256,
                expected_internal_sha256=expected_v67_internal_sha256,
            )

    def status(self) -> dict[str, Any]:
        branches = self.store.list()
        human = sum(
            item.get("execution_kind")
            == "v65_injected_transport_fixture_branch"
            for item in branches
        )
        return {
            "schema": STATUS_SCHEMA,
            "status": "ready",
            "branch_count": len(branches),
            "sealed_offline_branch_count": human,
            "explicit_human_branch_selection_required": True,
            "prepared_proposals_in_memory": 0,
            "real_authorization_granted": False,
            "saved_key_read": False,
            "live_command_available": False,
        }

    def _eligible_record(self, branch_id: str) -> dict[str, Any]:
        try:
            record = self.store.load(branch_id)
        except BranchError as error:
            raise PreparationError(
                str(error),
                code=error.code,
            ) from error
        change = record.get("change", {})
        parent = record.get("parent", {})
        execution = record.get("execution", {})
        if (
            change.get("actor") != "human_operator"
            or change.get("user_supplied") is not True
        ):
            raise PreparationError(
                "该分支由离线示例文件提供，不能进入真实运行授权准备",
                code="HUMAN_BRANCH_INPUT_REQUIRED",
            )
        if (
            change.get("scope") != "public_simulation_condition"
            or change.get("before") != PUBLIC_CONDITION
            or change.get("other_inputs_changed") is not False
            or change.get("private_state_identical") is not True
        ):
            raise PreparationError(
                "分支修改范围超出单一公开模拟条件",
                code="BRANCH_CHANGE_SCOPE_INVALID",
            )
        try:
            condition = validate_new_condition(change.get("after"))
        except BranchError as error:
            raise PreparationError(
                str(error),
                code=error.code,
            ) from error
        if change.get("after") != condition:
            raise PreparationError(
                "分支条件在封存后被改写",
                code="BRANCH_CONDITION_DRIFT",
            )
        if (
            parent.get("case_id") != PARENT_CASE_ID
            or parent.get("artifact_sha256")
            != self.expected_parent_artifact_sha256
            or parent.get("checkpoint", {}).get("checkpoint_id")
            != CHECKPOINT_ID
            or parent.get("parent_remains_immutable") is not True
        ):
            raise PreparationError(
                "父案例、摘要或提议前检查点不匹配",
                code="BRANCH_PARENT_BINDING_INVALID",
            )
        if (
            execution.get("kind")
            != "v65_injected_transport_fixture_branch"
            or execution.get("real_model_output") is not False
            or execution.get("real_model_calls") != 0
            or execution.get("automatic_retry") is not False
        ):
            raise PreparationError(
                "来源分支不是冻结的 v67 离线假运输分支",
                code="BRANCH_ORIGIN_INVALID",
            )
        lineage = record.get("lineage", {})
        if (
            record.get("simulation_only") is not True
            or record.get("human_confirmed") is not False
            or lineage.get("parent_case_id") != PARENT_CASE_ID
            or lineage.get("parent_artifact_sha256")
            != self.expected_parent_artifact_sha256
            or lineage.get("checkpoint_id") != CHECKPOINT_ID
            or lineage.get("child_branch_id") != record.get("branch_id")
            or lineage.get("relation") != "counterfactual_child"
        ):
            raise PreparationError(
                "分支血缘或模拟边界无效",
                code="BRANCH_LINEAGE_INVALID",
            )
        return record

    def prepare(self, branch_id: str) -> dict[str, Any]:
        record = self._eligible_record(branch_id)
        plan = _budget_plan()
        if plan["combined_conservative_reservation_cny"] != "7.129728":
            raise PreparationError(
                "保守预留与冻结上限不一致",
                code="BUDGET_RESERVATION_DRIFT",
            )
        proposal: dict[str, Any] = {
            "schema": PROPOSAL_SCHEMA,
            "title": "v68 单个人工分支真实运行授权建议（尚未授权）",
            "created_at": utc_now(),
            "source_branch": {
                "branch_id": record["branch_id"],
                "artifact_sha256": record["artifact_sha256"],
                "schema": record["schema"],
                "branch_store_append_only": True,
            },
            "human_choice": {
                "actor": "human_operator",
                "user_supplied": True,
                "public_condition": record["change"]["after"],
                "public_condition_sha256": canonical_sha256(
                    record["change"]["after"]
                ),
                "before": record["change"]["before"],
                "only_public_condition_changed": True,
            },
            "parent": {
                "case_id": PARENT_CASE_ID,
                "artifact_sha256": record["parent"]["artifact_sha256"],
                "checkpoint_id": CHECKPOINT_ID,
                "parent_remains_immutable": True,
            },
            "scope": (
                "仅从该人工分支的已封存提议前检查点复制 v65 合成人物、"
                "事件和公开信息，采用 human_choice.public_condition 作为"
                "新的公开场景条件，经 v65 四端口重新运行一个单日合成案例。"
                "接受、反提议、拒绝、边界、暂缓或退出均允许，不预设结果。"
                "该建议不会读取 Key、创建账本或发起调用。"
            ),
            "plan": plan,
            "authorization": {
                "marker_reserved": AUTHORIZATION_MARKER_RESERVED,
                "real_authorization_granted": False,
                "saved_key_read": False,
                "live_runner_available": False,
                "execution_allowed": False,
                "decision": (
                    "尚未实现 v68 live 执行入口；即使负责人另行批准，"
                    "也必须先建设并冻结默认关闭的运行器，不能复用本层"
                    "建议直接调用 API。"
                ),
            },
            "release_binding": {
                "v67_release_verified_strictly": self.verify_release,
                "v67_freeze_file_sha256": (
                    self._release["file_sha256"]
                    if self._release is not None
                    else None
                ),
                "v67_freeze_internal_sha256": (
                    self._release["freeze_sha256"]
                    if self._release is not None
                    else None
                ),
                "isolated_test_override": not self.verify_release,
            },
            "real_profile_in_scope": False,
            "formal_holdout_in_scope": False,
            "manual_review_required": True,
            "automatic_retry_fixup_or_scope_expansion_allowed": False,
        }
        proposal["proposal_sha256"] = canonical_sha256(proposal)
        return proposal


__all__ = [
    "AUTHORIZATION_MARKER_RESERVED",
    "MODEL_ID",
    "PROPOSAL_SCHEMA",
    "PreparationCompiler",
    "PreparationError",
    "STATUS_SCHEMA",
    "V65_FREEZE_FILE_SHA256",
    "V65_FREEZE_INTERNAL_SHA256",
    "V67_FREEZE_FILE_SHA256",
    "V67_FREEZE_INTERNAL_SHA256",
    "verify_v65_dependency",
    "verify_v67_release",
]
