"""Zero-API retrieval audit and isolated preparation for the v30 pilot."""

from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
PROJECT = PROTOTYPE.parent
for directory in (
    PROTOTYPE, HERE.parent / "v22", HERE.parent / "v28",
    HERE.parent / "v24", HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from model_rules import ModelValidationError
from profile_fields import SCENE
from retrieval import search_entries_traced
from stage_c_formal_eval_hanxu_v3 import profile_path, validate_profile
from topic_profile import _export_directory, load_profile_entries
from v22_natural import evidence_payload
from v30_cases import (
    CASES, FORMAT, cases_sha256, question_bundle, validate_cases,
)
from v30_review import participant_page, validate_receipt


APPDATA = Path(
    os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")
) / "DormAgent"
DEFAULT_DIRECTORY = APPDATA / "development" / "v30-real-retrieval-e2e-v1"
AUDIT_FORMAT = "v30-retrieval-audit-private-v1"
SUMMARY_FORMAT = "v30-retrieval-audit-summary-v1"
RUN_CAP = "3.00"
KIT_FILES = (
    "preparation.json", "本人独立作答.html", "题目.md", "使用说明.txt",
)


def digest(value):
    return sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def external_directory(directory):
    target = _export_directory(directory, "v30-export-guard")
    project = PROJECT.resolve()
    if target == project or project in target.parents:
        raise ValueError("真人开发材料必须保存在项目目录之外")
    return target


def path_outside_project(path):
    target = Path(path).absolute().resolve()
    project = PROJECT.resolve()
    if target == project or project in target.parents:
        raise ValueError("真人开发回执不能放在项目目录中")
    return target


def code_hashes():
    paths = list(HERE.glob("*.py"))
    paths += [
        HERE.parent / "v22" / name
        for name in ("v22_natural.py", "v22_client.py")
    ]
    paths += [
        HERE.parent / "v28" / "v28_protocol.py",
        HERE.parent / "v29" / "v29_protocol.py",
        HERE.parent / "v24" / "v24_review.py",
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
        raise FileNotFoundError("v30 绑定的代码文件缺失：" + ", ".join(missing))
    return {
        str(path.relative_to(PROJECT)): sha256(path.read_bytes()).hexdigest()
        for path in sorted(paths)
    }


def _rejection_reason(entry):
    if entry.status != "用户确认":
        return "not_user_confirmed"
    if entry.scene != SCENE:
        return "not_dorm_scene"
    try:
        evidence_payload([entry])
    except ModelValidationError as error:
        code = getattr(error, "code", "")
        if code == "POINT_DENIED" or entry.sensitivity == "高":
            return "high_sensitivity_or_privacy"
        if entry.valid_until:
            return "expired_or_invalid_expiry"
        if "他人" in str(error) or "私人" in str(error) or "隐私" in str(error):
            return "third_party_or_private_detail"
        return "other_safety_filter"
    except ValueError:
        return "expired_or_invalid_entry"
    return None


def safe_profile_entries(entries):
    """Match the entries that can enter a v22/v28 model payload."""
    safe, rejected = [], Counter()
    for entry in entries:
        reason = _rejection_reason(entry)
        if reason is None:
            safe.append(entry)
        else:
            rejected[reason] += 1
    return sorted(safe, key=lambda entry: entry.id), dict(sorted(rejected.items()))


def resolve_anchors(cases, entries):
    by_ref = defaultdict(list)
    for entry in entries:
        by_ref[entry.source_ref].append(entry)
    resolved = {}
    for case in cases:
        rows = []
        for ref in case["anchors"]:
            matches = by_ref.get(ref, [])
            if not matches:
                raise ValueError(f"本轮锚点在可发送的本人确认资料中不存在：{ref}")
            for entry in sorted(matches, key=lambda item: item.id):
                rows.append({
                    "ref": ref,
                    "entry": entry,
                    "conditional": bool(entry.condition.strip())
                    and entry.condition.strip() not in {
                        "无特定条件", "通用", "不限",
                    },
                })
        if not rows:
            raise ValueError("本题没有可用锚点")
        resolved[case["id"]] = rows
    return resolved


def _empty_totals():
    return {
        "questions": 0,
        "anchor_occurrences": 0,
        "anchor_hits_top1": 0,
        "anchor_hits_top3": 0,
        "condition_anchor_occurrences": 0,
        "condition_anchor_hits_top3": 0,
        "condition_anchor_missed_at_gate": 0,
        "all_anchors_found": 0,
        "at_least_one_anchor_found": 0,
        "empty_top3": 0,
        "top3_occurrences": 0,
        "unanchored_top3_occurrences": 0,
        "missing_anchor_stages": Counter(),
        "accepted_beyond_top3": 0,
        "_reciprocal_rank_sum": 0.0,
    }


def _finalize_totals(raw):
    value = deepcopy(raw)
    reciprocal = value.pop("_reciprocal_rank_sum")
    occurrences = value["anchor_occurrences"]
    value["anchor_recall_at_1"] = (
        round(value["anchor_hits_top1"] / occurrences, 4) if occurrences else 0.0
    )
    value["anchor_recall_at_3"] = (
        round(value["anchor_hits_top3"] / occurrences, 4) if occurrences else 0.0
    )
    value["anchor_mrr"] = round(reciprocal / occurrences, 4) if occurrences else 0.0
    value["missing_anchor_stages"] = dict(
        sorted(value["missing_anchor_stages"].items())
    )
    return value


def audit_mode(cases, anchors, entries, mode, provider=None):
    """One retrieval mode. Public rows contain no profile IDs or profile text."""
    started = time.perf_counter()
    totals = _empty_totals()
    public_rows, private_rows = [], []
    hit_keys = set()
    for case in cases:
        ordered, trace = search_entries_traced(
            entries,
            case["question"],
            vector_provider=provider if mode == "vector" else None,
            retrieval_mode=mode,
        )
        top3 = ordered[:3]
        rank_by_id = {
            entry.id: rank for rank, (entry, _score) in enumerate(ordered, start=1)
        }
        trace_by_id = {row["id"]: row for row in trace}
        anchor_rows, missing, public_anchor_rows = [], [], []
        hit_ids = set()
        for anchor in anchors[case["id"]]:
            entry = anchor["entry"]
            rank = rank_by_id.get(entry.id)
            in_top3 = rank is not None and rank <= 3
            if in_top3:
                hit_ids.add(entry.id)
                hit_keys.add((case["id"], anchor["ref"], entry.id))
                totals["anchor_hits_top3"] += 1
                if rank == 1:
                    totals["anchor_hits_top1"] += 1
                totals["_reciprocal_rank_sum"] += 1.0 / rank
                if anchor["conditional"]:
                    totals["condition_anchor_hits_top3"] += 1
            else:
                stage = trace_by_id.get(entry.id, {}).get("stage", "not_in_trace")
                if stage == "accepted":
                    stage = "accepted_beyond_top3"
                    totals["accepted_beyond_top3"] += 1
                totals["missing_anchor_stages"][stage] += 1
                if anchor["conditional"] and stage == "applicability_gate":
                    totals["condition_anchor_missed_at_gate"] += 1
                missing.append({
                    "anchor_ref": anchor["ref"],
                    "stage": stage,
                    "rank": rank,
                    "conditional": anchor["conditional"],
                })
            if anchor["conditional"]:
                totals["condition_anchor_occurrences"] += 1
            totals["anchor_occurrences"] += 1
            public_anchor_rows.append({
                "anchor_ref": anchor["ref"],
                "in_top3": in_top3,
                "rank": rank,
                "conditional": anchor["conditional"],
            })
            anchor_rows.append({
                "ref": anchor["ref"],
                "entry_id": entry.id,
                "in_top3": in_top3,
                "rank": rank,
                "trace": trace_by_id.get(entry.id),
            })
        totals["questions"] += 1
        totals["top3_occurrences"] += len(top3)
        totals["unanchored_top3_occurrences"] += sum(
            entry.id not in hit_ids for entry, _score in top3
        )
        if not top3:
            totals["empty_top3"] += 1
        if len(hit_ids) == len(anchors[case["id"]]):
            totals["all_anchors_found"] += 1
        if hit_ids:
            totals["at_least_one_anchor_found"] += 1
        public_rows.append({
            "id": case["id"],
            "anchor_occurrences": len(anchors[case["id"]]),
            "anchor_hits_top3": len(hit_ids),
            "anchor_hits_top1": sum(
                row["rank"] == 1 for row in anchor_rows
            ),
            "all_anchors_found": len(hit_ids) == len(anchors[case["id"]]),
            "at_least_one_anchor_found": bool(hit_ids),
            "top3_count": len(top3),
            "unanchored_top3_count": sum(
                entry.id not in hit_ids for entry, _score in top3
            ),
            "missing_anchors": missing,
            "anchors": public_anchor_rows,
        })
        private_rows.append({
            "id": case["id"],
            "retrieved_top3": [
                {
                    "entry_id": entry.id,
                    "rank": rank,
                    "score": score,
                    "is_anchor": entry.id in hit_ids,
                }
                for rank, (entry, score) in enumerate(top3, start=1)
            ],
            "anchors": anchor_rows,
            "trace": trace,
        })
    elapsed = round(time.perf_counter() - started, 3)
    summary = _finalize_totals(totals)
    summary["elapsed_seconds"] = elapsed
    summary["trace_stage_counts"] = dict(sorted(Counter(
        row.get("stage", "unknown")
        for result in private_rows
        for row in result["trace"]
    ).items()))
    return {
        "mode": mode,
        "summary": summary,
        "rows": public_rows,
        "_private_rows": private_rows,
        "_hit_keys": hit_keys,
    }


def audit_zero_model(*, cases=CASES, entries=None, contract=None, provider=None):
    validate_cases(cases)
    if entries is None:
        profile = profile_path()
        if contract is None:
            contract = validate_profile(profile)
        loaded = load_profile_entries(profile)
    else:
        loaded = entries
    safe, rejected = safe_profile_entries(loaded)
    anchors = resolve_anchors(cases, safe)
    keyword = audit_mode(cases, anchors, safe, "keyword")
    if provider is None:
        from local_reranker import load_local_retrieval_provider
        provider = load_local_retrieval_provider()
    vector = audit_mode(cases, anchors, safe, "vector", provider)
    if entries is None and validate_profile(profile) != contract:
        raise ValueError("审计过程中已确认画像发生变化")

    key_hits = keyword["_hit_keys"]
    vec_hits = vector["_hit_keys"]
    comparison = {
        "anchor_hit_both": len(key_hits & vec_hits),
        "anchor_hit_keyword_only": len(key_hits - vec_hits),
        "anchor_hit_vector_only": len(vec_hits - key_hits),
        "anchor_hit_neither": (
            keyword["summary"]["anchor_occurrences"]
            - len(key_hits | vec_hits)
        ),
    }
    public = {
        "format": SUMMARY_FORMAT,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "api_requests": 0,
        "external_model_calls": 0,
        "local_models_used": ["Qwen3-Embedding", "Qwen3-Reranker"],
        "formal_holdout": False,
        "scope": (
            "真实确认画像上的开发检索审计；锚点是人工已有背景，不是穷尽金标准。"
            "未锚定的返回项不等于无关或错误。"
        ),
        "safe_entry_population": len(safe),
        "filtered_out_counts": rejected,
        "cases_sha256": cases_sha256(cases),
        "code_sha256": digest(code_hashes()),
        "mode_comparison": comparison,
        "modes": {
            "keyword": {
                "summary": keyword["summary"], "rows": keyword["rows"],
            },
            "vector": {
                "summary": vector["summary"], "rows": vector["rows"],
            },
        },
    }
    private = {
        **public,
        "format": AUDIT_FORMAT,
        "profile": contract,
        "modes": {
            "keyword": {
                "summary": keyword["summary"],
                "rows": keyword["_private_rows"],
            },
            "vector": {
                "summary": vector["summary"],
                "rows": vector["_private_rows"],
            },
        },
    }
    return public, private


def _kit_instruction():
    return """v30 宿舍新事件独立作答说明

1. 解压后直接用浏览器打开“本人独立作答.html”。
2. 在看到本轮任何 Agent 回答之前，按真实想法逐题回答，或明确勾选跳过。
3. 全部完成后先下载 v30-private-answers.json。私人答案由你自行保管，不要放进项目目录，也不要发给开发 Agent 或任何模型 API。
4. 勾选独立作答确认后，再下载 v30-completion-receipt.json。回执只含题集哈希、完成数量和确认项，不含答案文字；可以只把回执交回开发侧。
5. 等 Agent 使用真实检索回答后，再打开另发的评价页，在浏览器内加载私人答案进行对照和评分。

页面不联网，不在服务器保存内容。刷新页面会丢失当前输入，请在离开前下载。
"""


def prepare_kit(directory=DEFAULT_DIRECTORY, *, cases=CASES, profile=None):
    directory = external_directory(directory)
    if any((directory / name).exists() for name in KIT_FILES):
        raise FileExistsError("本轮准备材料已存在，不能覆盖")
    validate_cases(cases)
    profile = profile_path() if profile is None else Path(profile)
    contract = validate_profile(profile)
    entries = load_profile_entries(profile)
    safe, rejected = safe_profile_entries(entries)
    resolve_anchors(cases, safe)
    bundle = question_bundle(cases)
    prepared = {
        "format": FORMAT,
        "purpose": "real_person_retrieval_end_to_end_development",
        "formal_holdout": False,
        "api_requests": 0,
        "participant_answers_read": False,
        "profile": contract,
        "profile_path": str(profile),
        "safe_entry_population": len(safe),
        "filtered_out_counts": rejected,
        "code_sha256": code_hashes(),
        "cases_sha256": cases_sha256(cases),
        "question_bundle": bundle,
        "items": [
            {
                "id": row["id"],
                "themes": list(row["themes"]),
                "kind": row["kind"],
                "question": row["question"],
                "anchors": list(row["anchors"]),
                "focus": row["focus"],
            }
            for row in cases
        ],
    }
    texts = {
        "preparation.json": json.dumps(prepared, ensure_ascii=False, indent=2),
        "本人独立作答.html": participant_page(bundle),
        "题目.md": (
            "# 宿舍新事件独立作答\n\n"
            "请先按自己的想法独立回答，可说明不确定或跳过。\n\n"
            + "\n\n".join(
                f"{item['id']}　{item['question']}" for item in bundle["questions"]
            )
        ),
        "使用说明.txt": _kit_instruction(),
    }
    directory.mkdir(parents=True, exist_ok=True)
    for name, text in texts.items():
        with (directory / name).open("x", encoding="utf-8") as output:
            output.write(text + "\n")
    return prepared


def verify_preparation(prepared):
    if (
        prepared.get("format") != FORMAT
        or prepared.get("formal_holdout") is not False
        or prepared.get("participant_answers_read") is not False
    ):
        raise ValueError("v30 准备材料格式或隔离标记不符")
    if prepared.get("code_sha256") != code_hashes():
        raise ValueError("v30 代码已变化，请建立新的准备版本")
    if prepared.get("cases_sha256") != cases_sha256():
        raise ValueError("v30 题集已变化")
    profile = profile_path()
    if (
        prepared.get("profile_path") != str(profile)
        or prepared.get("profile") != validate_profile(profile)
    ):
        raise ValueError("已确认画像版本发生变化")
    safe, _rejected = safe_profile_entries(load_profile_entries(profile))
    resolve_anchors(CASES, safe)
    if prepared.get("question_bundle") != question_bundle():
        raise ValueError("v30 独立作答材料与冻结题集不符")


def read_completion_receipt(path, prepared):
    """Read only a strict content-free receipt, never a private-answer file."""
    path = path_outside_project(path)
    if path.name != "v30-completion-receipt.json":
        raise ValueError("只接收 v30-completion-receipt.json，不读取私人答案")
    if not path.is_file():
        raise FileNotFoundError("完成回执不存在")
    raw = json.loads(path.read_text(encoding="utf-8"))
    return validate_receipt(
        raw, prepared["question_bundle"]["questions_sha256"]
    )


__all__ = [
    "AUDIT_FORMAT", "DEFAULT_DIRECTORY", "FORMAT", "KIT_FILES", "RUN_CAP",
    "SUMMARY_FORMAT", "audit_zero_model", "code_hashes", "external_directory",
    "path_outside_project", "prepare_kit", "read_completion_receipt",
    "resolve_anchors", "safe_profile_entries", "verify_preparation",
]
