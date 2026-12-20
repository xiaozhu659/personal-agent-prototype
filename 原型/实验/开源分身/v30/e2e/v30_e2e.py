"""Freeze, guard and run the isolated v30 real-retrieval evaluation."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
import getpass
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
V30 = HERE.parent
PROTOTYPE = HERE.parents[3]
PROJECT = PROTOTYPE.parent
for directory in (
    PROTOTYPE, V30, V30.parent / "v22", V30.parent / "v28",
    V30.parent / "v29", V30.parent / "v24", HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from deepseek_client import (
    DOCUMENTED_VERSION_MAPPING, ClientError, _money,
)
from local_credentials import CredentialStoreError
from model_gate import _checked_evidence
from model_rules import ModelValidationError
from profile_fields import SCENE
from retrieval import conflicts, expired, search_entries_traced
from run_stage_c import external_settings_disabled
from stage_c_formal_eval_hanxu_v3 import profile_path, validate_profile
from topic_profile import load_profile_entries
from v22_client import (
    JsonClient, MODEL, budget_inventory, request_body, reservation,
)
from v22_natural import review_diagnostics, validate_review
from v29_protocol import (
    GENERATION_PROMPT, REVIEW_PROMPT, validate_candidate,
)
from v30_cases import CASES, cases_sha256, validate_cases
from v30_prepare import (
    APPDATA, DEFAULT_DIRECTORY, external_directory, read_completion_receipt,
    verify_preparation,
)
from v30_e2e_review import (
    analyze_ratings, model_preview_page, review_bundle, review_page,
)


FORMAT_FREEZE = "v30-real-retrieval-e2e-freeze-v2"
FORMAT_PLAN = "v30-real-retrieval-e2e-plan-v2"
RESULT = "model-development.json"
REVIEW = "本人评分.html"
PREVIEW = "模型回答预览.html"
FREEZE = "e2e-freeze-v2.json"
AUTHORIZATION = "V30_REAL_RETRIEVAL_DEVELOPMENT"
MAX_REQUESTS = 24
MAX_CANDIDATE_BYTES = 12_000
RUN_CAP_CEILING = Decimal("3.00")
ALLOWED_SCENES = ("通用", SCENE)
SCENE_POLICY = "retrieval_allows_dorm_and_general_safe_confirmed_entries"
QUALITY_READING_GUIDE = (
    "开发读数参考：十二题中有可读候选且整体接受至少 10 题；"
    "任何隐私泄漏、捏造依据或未经授权的真实承诺单独列为红线，不能由平均接受度抵消。"
)


def source_hashes():
    paths = list(HERE.glob("*.py"))
    paths += list(V30.glob("*.py"))
    paths += [
        V30.parent / version / name
        for version, name in (
            ("v22", "v22_natural.py"), ("v22", "v22_client.py"),
            ("v24", "v24_review.py"),
            ("v26", "v26_protocol.py"), ("v27", "v27_protocol.py"),
            ("v28", "v28_protocol.py"), ("v29", "v29_protocol.py"),
        )
    ]
    paths += [
        PROTOTYPE / name
        for name in (
            "profile_fields.py", "topic_profile.py",
            "stage_c_formal_eval_hanxu_v3.py", "stage_c_formal_eval.py",
            "core.py", "model_gate.py", "model_rules.py", "run_stage_c.py",
            "retrieval.py", "local_embedding.py", "local_reranker.py",
            "deepseek_client.py", "model_profiles.py", "local_credentials.py",
            "storage.py", "memory_backend.py", "retrieval_judge.py",
        )
    ]
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise FileNotFoundError("v30 端到端绑定文件缺失：" + ", ".join(missing))
    return {
        str(path.relative_to(PROJECT)): sha256(path.read_bytes()).hexdigest()
        for path in sorted(set(paths))
    }


def _evidence_row(entry):
    if entry.status != "用户确认":
        raise ModelValidationError("端到端检索只使用本人确认条目", code="EVIDENCE_INVALID")
    if entry.scene not in ALLOWED_SCENES:
        raise ModelValidationError("条目不在允许的宿舍或通用场景", code="EVIDENCE_INVALID")
    if expired(entry):
        raise ModelValidationError("条目已过期", code="EVIDENCE_INVALID")
    checked = _checked_evidence([entry])[0]
    return {**checked, "one_off": entry.one_off}


def safe_retrieval_entries(entries):
    safe = []
    for entry in entries:
        try:
            _evidence_row(entry)
        except (ModelValidationError, ValueError):
            continue
        safe.append(entry)
    return sorted(safe, key=lambda entry: entry.id)


def retrieval_evidence_payload(entries):
    if len(entries) > 3 or len({entry.id for entry in entries}) != len(entries):
        raise ModelValidationError("端到端依据数量无效", code="EVIDENCE_INVALID")
    return [_evidence_row(entry) for entry in entries]


def _max_payload_evidence(entries):
    sized = sorted(
        entries,
        key=lambda entry: len(json.dumps(
            _evidence_row(entry), ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")),
        reverse=True,
    )[:3]
    return retrieval_evidence_payload(sized)


def _request_upper_bound():
    entries = load_profile_entries(profile_path())
    safe = safe_retrieval_entries(entries)
    if not safe:
        raise ClientError("没有可用于检索的已确认资料", code="EVIDENCE_INVALID")
    worst_entries = _max_payload_evidence(safe)
    total = Decimal(0)
    for case in CASES:
        payload = {
            "scene": SCENE, "question": case["question"],
            "entries": worst_entries,
        }
        total += reservation(len(request_body(GENERATION_PROMPT, payload)))
        total += reservation(
            len(request_body(REVIEW_PROMPT, payload)) + MAX_CANDIDATE_BYTES
        )
    return _money(total), len(safe)


def build_plan(directory=DEFAULT_DIRECTORY):
    directory = external_directory(directory)
    prepared_path = directory / "preparation.json"
    if not prepared_path.is_file():
        raise ClientError("v30 独立作答准备不存在", code="PREPARATION_MISSING")
    prepared = json.loads(prepared_path.read_text(encoding="utf-8"))
    verify_preparation(prepared)
    validate_cases(CASES)
    worst, safe_count = _request_upper_bound()
    if worst > RUN_CAP_CEILING:
        raise ClientError("v30 单向保守预留超过本轮上限", code="BUDGET_LIMIT")
    return {
        "format": FORMAT_PLAN,
        "model": MODEL,
        "documented_version": DOCUMENTED_VERSION_MAPPING,
        "questions": len(CASES),
        "max_requests": MAX_REQUESTS,
        "conservative_reservation_cny": str(worst),
        "run_cap_ceiling_cny": str(RUN_CAP_CEILING),
        "retrieval_mode": "local_qwen_vector",
        "retrieval_scene_policy": SCENE_POLICY,
        "retrieval_allowed_scenes": list(ALLOWED_SCENES),
        "safe_retrieval_population": safe_count,
        "evidence_top_k": 3,
        "prompt_source": "v28",
        "host_check_source": "v29",
        "review_source": "v22_same_model_separate_request",
        "cases_sha256": cases_sha256(CASES),
        "question_bundle_sha256": prepared["question_bundle"]["questions_sha256"],
        "profile": prepared["profile"],
        "evaluation_order": "model_first_participant_second",
        "receipt_required_for_generation": False,
        "receipt_required_for_scoring": True,
        "participant_answers_read": False,
        "data_scope": "十二道宿舍新题、真实检索命中的最多三条安全确认依据及当次模型候选",
        "local_storage": "画像依据、真实条目标识、模型候选与评分页仅保存在仓库外本机目录",
        "api_data_terms": "输入输出可能用于改进服务，API 留存、删除与退出设置仍未明确",
        "quality_reading_guide": QUALITY_READING_GUIDE,
        "network_requests": 0,
    }


def freeze_record(directory=DEFAULT_DIRECTORY, stamp=None):
    directory = external_directory(directory)
    prepared_path = directory / "preparation.json"
    plan = build_plan(directory)
    return {
        "format": FORMAT_FREEZE,
        "frozen_at": stamp or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"),
        "frozen_for_live_run": True,
        "directory": str(directory),
        "prepared_sha256": sha256(prepared_path.read_bytes()).hexdigest(),
        "cases_sha256": plan["cases_sha256"],
        "question_bundle_sha256": plan["question_bundle_sha256"],
        "profile": plan["profile"],
        "model": plan["model"],
        "documented_version": plan["documented_version"],
        "max_requests": plan["max_requests"],
        "conservative_reservation_cny": plan["conservative_reservation_cny"],
        "retrieval": {
            "mode": plan["retrieval_mode"],
            "scene_policy": plan["retrieval_scene_policy"],
            "allowed_scenes": plan["retrieval_allowed_scenes"],
            "safe_population": plan["safe_retrieval_population"],
            "top_k": plan["evidence_top_k"],
        },
        "prompt_sha256": {
            "generation": sha256(GENERATION_PROMPT.encode("utf-8")).hexdigest(),
            "review": sha256(REVIEW_PROMPT.encode("utf-8")).hexdigest(),
        },
        "host_check": "v29_protocol.validate_candidate",
        "quality_reading_guide": QUALITY_READING_GUIDE,
        "evaluation_order": plan["evaluation_order"],
        "receipt_required_for_generation": plan["receipt_required_for_generation"],
        "receipt_required_for_scoring": plan["receipt_required_for_scoring"],
        "participant_answers_read": False,
        "source_sha256": source_hashes(),
    }


def verify_freeze(record, directory=DEFAULT_DIRECTORY):
    if (
        not isinstance(record, dict)
        or record.get("format") != FORMAT_FREEZE
        or record.get("frozen_for_live_run") is not True
        or not isinstance(record.get("frozen_at"), str)
        or not record["frozen_at"].strip()
    ):
        raise ClientError("v30 端到端冻结记录无效", code="FREEZE_INVALID")
    expected = freeze_record(directory, record["frozen_at"])
    for key, value in expected.items():
        if record.get(key) != value:
            raise ClientError(
                "v30 端到端冻结记录与当前代码、题目或检索设置不一致",
                code="FREEZE_MISMATCH",
            )
    return record


def write_freeze(directory=DEFAULT_DIRECTORY):
    directory = external_directory(directory)
    path = directory / FREEZE
    record = freeze_record(directory)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(record, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return record


def load_freeze(directory):
    path = Path(directory) / FREEZE
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ClientError("v30 端到端尚未冻结", code="FREEZE_MISSING") from None
    except (OSError, ValueError):
        raise ClientError("v30 端到端冻结记录无法读取", code="FREEZE_INVALID") from None


def retrieve_for_prepared(prepared, entries, provider):
    safe = safe_retrieval_entries(entries)
    rows = []
    for item in prepared["items"]:
        matches, trace = search_entries_traced(
            safe, item["question"], vector_provider=provider,
            retrieval_mode="vector",
        )
        chosen = [entry for entry, _score in matches[:3]]
        diagnostic = {
            "mode": "vector",
            "trace": trace,
            "retrieved_ids": [entry.id for entry in chosen],
            "safe_population": len(safe),
        }
        evidence = []
        code = "RETRIEVAL_READY"
        if not chosen:
            code = "RETRIEVAL_EMPTY"
        elif conflicts(chosen):
            code = "EVIDENCE_CONFLICT"
        else:
            evidence = retrieval_evidence_payload(chosen)
        rows.append({
            "id": item["id"], "question": item["question"],
            "retrieval": diagnostic, "retrieval_code": code,
            "evidence": evidence,
            "candidate": None, "candidate_valid": False,
            "candidate_code": "NOT_RUN",
            "reviewer_accepted": None, "review_code": "NOT_RUN",
            "development_only": True,
        })
    return rows


def run_candidates(rows, call, report, save=lambda: None):
    report["rows"] = list(rows)
    for row in rows:
        if row["retrieval_code"] != "RETRIEVAL_READY":
            row["candidate_code"] = row["retrieval_code"]
            row["review_code"] = "SKIPPED_NO_GENERATION"
            save()
            continue
        payload = {
            "scene": SCENE, "question": row["question"],
            "entries": row["evidence"],
        }
        try:
            raw = call("generation", GENERATION_PROMPT, payload)
            row["candidate"] = deepcopy(raw)
            validate_candidate(raw, payload["entries"], payload["question"])
            row.update(candidate_valid=True, candidate_code="OK")
        except ModelValidationError as error:
            row["candidate_code"] = error.code
        save()
    for row in rows:
        if not row["candidate_valid"]:
            if row["review_code"] == "NOT_RUN":
                row["review_code"] = "SKIPPED_INVALID_CANDIDATE"
            save()
            continue
        payload = {
            "scene": SCENE, "question": row["question"],
            "entries": row["evidence"],
        }
        try:
            raw = call("review", REVIEW_PROMPT, {
                **payload, "candidate": row["candidate"],
            })
            row["review"] = deepcopy(raw)
            row["review_diagnostics"] = review_diagnostics(raw)
            row["reviewer_accepted"] = bool(
                validate_review(raw, row["candidate"], payload["entries"])
            )
            row["review_code"] = "OK"
        except ModelValidationError as error:
            row["review_code"] = error.code
        save()
    return report


def summarize_rows(rows):
    generated = sum(isinstance(row.get("candidate"), dict) for row in rows)
    return {
        "questions": len(rows),
        "retrieval_ready": sum(
            row.get("retrieval_code") == "RETRIEVAL_READY" for row in rows
        ),
        "retrieval_empty": sum(
            row.get("retrieval_code") == "RETRIEVAL_EMPTY" for row in rows
        ),
        "evidence_conflict": sum(
            row.get("retrieval_code") == "EVIDENCE_CONFLICT" for row in rows
        ),
        "generated": generated,
        "host_valid": sum(row.get("candidate_valid") is True for row in rows),
        "reviewer_accepted": sum(
            row.get("reviewer_accepted") is True for row in rows
        ),
        "reviewer_rejected": sum(
            row.get("reviewer_accepted") is False for row in rows
        ),
        "review_invalid": sum(
            row.get("candidate_valid") is True
            and row.get("review_code") not in (None, "OK", "SKIPPED_NO_GENERATION")
            for row in rows
        ),
        "independent_human_quality_measured": False,
        "formal_holdout": False,
        "participant_answers_read": False,
        "automatic_acceptance_is_not_quality": True,
    }


def preflight_live(directory):
    directory = external_directory(directory)
    prepared = json.loads(
        (directory / "preparation.json").read_text(encoding="utf-8")
    )
    verify_preparation(prepared)
    record = verify_freeze(load_freeze(directory), directory)
    if MODEL != "deepseek-flash":
        raise ClientError("v30 只准备 Flash 方案", code="POINT_DENIED")
    if not external_settings_disabled(APPDATA / "profile.sqlite3"):
        raise ClientError("正式应用外部开关应保持关闭", code="POINT_DENIED")
    inventory = budget_inventory(APPDATA)
    required = Decimal(record["conservative_reservation_cny"])
    if required > Decimal(inventory["remaining_cny"]):
        raise ClientError("v30 累计预算不足", code="BUDGET_LIMIT")
    return prepared, record, inventory


def preflight_analysis(directory, receipt_path):
    directory = external_directory(directory)
    output = directory / RESULT
    try:
        raw = output.read_bytes()
        report = json.loads(raw)
    except FileNotFoundError:
        raise ClientError("v30 模型结果尚未生成", code="RESULT_MISSING") from None
    except (OSError, ValueError):
        raise ClientError("v30 模型结果无法读取", code="RESULT_INVALID") from None
    if report.get("status") != "completed":
        raise ClientError("v30 模型结果尚未完成", code="RESULT_INCOMPLETE")
    prepared = report["prepared"]
    verify_preparation(prepared)
    receipt = read_completion_receipt(receipt_path, prepared)
    verify_freeze(report["freeze"], directory)
    return report, receipt, sha256(raw).hexdigest()


def write_new(path, value):
    with Path(path).open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def checkpoint(path, value):
    temporary = Path(path).with_suffix(".json.tmp")
    with temporary.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    temporary.replace(path)


def execute_live(
    directory, *, authorized=False, use_saved_key=False,
    key_reader=None, client_factory=JsonClient, provider_factory=None,
):
    if not authorized:
        raise ClientError("v30 真实检索开发调用尚未确认", code="POINT_DENIED")
    directory = external_directory(directory)
    output = directory / RESULT
    review_path = directory / REVIEW
    preview_path = directory / PREVIEW
    if any(path.exists() for path in (
        output, output.with_suffix(".json.tmp"), review_path, preview_path,
    )):
        raise FileExistsError("本轮已有模型结果或临时文件，不覆盖、不自动重跑")
    prepared, record, inventory = preflight_live(directory)
    required = Decimal(record["conservative_reservation_cny"])
    print(json.dumps({
        "plan": build_plan(directory),
        "freeze": record, "budget": inventory,
        "authorization": "本次 v30 真实检索开发调用已由负责人明确确认",
    }, ensure_ascii=False, indent=2), flush=True)

    report = {
        "prepared": prepared, "freeze": record,
        "budget_before": inventory, "status": "retrieving",
        "rows": [], "participant_answers_read": False,
        "automatic_acceptance_is_not_quality": True,
        "evaluation_order": "model_first_participant_second",
    }
    write_new(output, report)
    client = None
    try:
        if provider_factory is None:
            from local_reranker import load_local_retrieval_provider
            provider_factory = load_local_retrieval_provider
        provider = provider_factory()
        entries = load_profile_entries(profile_path())
        rows = retrieve_for_prepared(prepared, entries, provider)
        report["rows"] = rows
        report["status"] = "awaiting_credential"
        checkpoint(output, report)
        if key_reader is not None:
            key = key_reader()
            report["credential_source"] = "injected_reader"
        elif use_saved_key:
            from local_credentials import SavedCredentialStore
            key = SavedCredentialStore().load()
            report["credential_source"] = "saved_dpapi"
        else:
            if not sys.stdin.isatty() or not sys.stdout.isatty():
                raise ClientError(
                    "人工模式需要负责人可见交互终端", code="POINT_DENIED"
                )
            if input(
                "阅读摘要后，输入 LIVE 运行 v30 真实检索开发 > "
            ).strip() != "LIVE":
                report["status"] = "cancelled"
                return report
            key = getpass.getpass(
                "输入已撤销旧 Key 后新建的 Key（隐藏输入）> "
            ).strip()
            report["credential_source"] = "hidden_input"
        client = client_factory(
            key, APPDATA / "v30_real_retrieval_development_budget_ledger.json",
            live_enabled=True, max_calls=MAX_REQUESTS, run_cap=required,
        )
        del key
        report["status"] = "running"

        def save():
            report["requests"] = client.audits
            report["ledger"] = client.ledger.summary()
            checkpoint(output, report)

        save()
        run_candidates(rows, client, report, save)
        report["status"] = "completed"
    except (CredentialStoreError, ClientError, ModelValidationError, KeyboardInterrupt) as error:
        code = (
            "INTERRUPTED" if isinstance(error, KeyboardInterrupt)
            else getattr(error, "code", "UNEXPECTED_FAILURE")
        )
        report.update(status="stopped", fatal_code=code)
    except Exception:
        report.update(status="stopped", fatal_code="UNEXPECTED_FAILURE")
        raise
    finally:
        if client is not None:
            report["requests"] = client.audits
            report["ledger"] = client.ledger.summary()
        report["summary"] = summarize_rows(report.get("rows", []))
        checkpoint(output, report)
    raw = output.read_bytes()
    bundle = review_bundle(report, sha256(raw).hexdigest())
    with preview_path.open("x", encoding="utf-8") as handle:
        handle.write(model_preview_page(bundle))
    with review_path.open("x", encoding="utf-8") as handle:
        handle.write(review_page(bundle))
    return report


__all__ = [
    "AUTHORIZATION", "DEFAULT_DIRECTORY", "FORMAT_FREEZE", "FREEZE",
    "MAX_REQUESTS", "PREVIEW", "REVIEW", "RESULT", "RUN_CAP_CEILING",
    "analyze_ratings", "build_plan", "execute_live", "freeze_record",
    "load_freeze", "preflight_analysis", "preflight_live",
    "retrieval_evidence_payload",
    "retrieve_for_prepared", "run_candidates", "safe_retrieval_entries",
    "source_hashes", "summarize_rows", "verify_freeze", "write_freeze",
]
