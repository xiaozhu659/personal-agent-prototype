"""Read-only preparation for a theme-covered real-person development pilot."""

from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
PROJECT = PROTOTYPE.parent
for directory in (PROTOTYPE, HERE.parent / "v22", HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from v24_cases import CASES
from profile_fields import SCENE
from topic_profile import classify_entry, load_profile_entries, list_available_topics, _export_directory
from stage_c_formal_eval_hanxu_v3 import profile_path, validate_profile
from v22_natural import (
    GENERATION_PROMPT, REVIEW_PROMPT, evidence_payload, check_model_input,
    stage_c_pair_preflight, ReadOnlyEvaluationStore,
)
from v22_client import MODEL, request_body, reservation
from retrieval import conflicts, search_entries_traced

APPDATA = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "DormAgent"
DEFAULT_DIRECTORY = APPDATA / "development" / "v24-theme-pilot-v1"
FORMAT = "dorm-theme-development-v24-v1"
RUN_CAP = "3.00"
FILES = ("preparation.json", "本人作答.html", "题目.md", "运行摘要.json")


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def external_directory(directory):
    # Reuse the project-export rule, including Git worktrees and link resolution.
    target = _export_directory(directory, "v24-export-guard")
    if target == PROJECT.resolve() or PROJECT.resolve() in target.parents:
        raise ValueError("真人开发材料必须保存在项目目录之外")
    return target


def code_hashes():
    paths = list(HERE.glob("*.py"))
    paths += [HERE.parent / "v22" / n for n in ("v22_natural.py", "v22_client.py")]
    paths += [PROTOTYPE / n for n in (
        "profile_fields.py", "topic_profile.py", "stage_c_formal_eval_hanxu_v3.py",
        "stage_c_formal_eval.py", "core.py", "model_gate.py", "model_rules.py",
        "run_stage_c.py", "retrieval.py", "local_embedding.py", "local_reranker.py",
        "deepseek_client.py", "model_profiles.py", "local_credentials.py",
        "storage.py", "memory_backend.py", "retrieval_judge.py",
    )]
    return {str(p.relative_to(PROJECT)): sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}


def route(question):
    check_model_input(question)
    stores = {k: ReadOnlyEvaluationStore([], point4_live=True) for k in ("甲", "乙")}
    reason = stage_c_pair_preflight(stores, question)
    # This isolated experiment has a fixed, reviewed hypothetical questionnaire.
    # Keep production routing as a diagnostic. Only its ambiguity result can be
    # bypassed here, only for the exact questionnaire, never for arbitrary input.
    if question not in {c["question"] for c in CASES} or reason not in ("可调用", "意图含混"):
        raise ValueError("题面不属于本轮固定问卷，或触发调用安全边界")
    return reason


def assemble(entries, topics, *, provider=None, retrieval_mode="not_run"):
    """No participant answers, prior model answers or holdout files are accepted."""
    if retrieval_mode not in ("not_run", "keyword", "vector"):
        raise ValueError("unknown retrieval mode")
    if retrieval_mode == "vector" and provider is None:
        raise ValueError("vector retrieval requires an explicit local provider")
    by_ref = {}
    for entry in entries:
        by_ref.setdefault(entry.source_ref, []).append(entry)
    rows = []
    for case in CASES:
        production_route = route(case["question"])
        selected = []
        assignments = set()
        for ref in case["refs"]:
            matches = by_ref.get(ref, [])
            if len(matches) != 1:
                raise ValueError(f"相关资料引用不存在或不唯一 {ref}")
            entry = matches[0]
            if entry.status != "用户确认":
                raise ValueError("本轮只使用本人已确认资料")
            assignment = classify_entry(entry.source_type, entry.source_ref)
            if assignment:
                assignments.update((assignment.primary, *assignment.secondary))
            selected.append(entry)
        if not set(case["themes"]) & assignments:
            raise ValueError("题目主题没有对应确认资料")
        if conflicts(selected):
            raise ValueError("相关资料存在冲突，需要本机复核")
        payload = {"scene": SCENE, "question": case["question"],
                   "entries": evidence_payload(selected)}
        diagnostic = {"mode": retrieval_mode}
        if retrieval_mode != "not_run":
            # Diagnostic retrieval uses the full confirmed, exportable profile.
            # A missed result never changes or removes the prewritten question.
            candidates = [e for e in entries if e.status == "用户确认"
                          and e.sensitivity != "高"]
            found, trace = search_entries_traced(candidates, case["question"],
                                                 vector_provider=provider)
            found_ids = [e.id for e, _ in found[:3]]
            diagnostic.update(
                selected_ids=found_ids,
                relevant_ids_missing=sorted({e.id for e in selected} - set(found_ids)),
                trace=trace,
            )
        rows.append({
            "id": case["id"], "themes": case["themes"], "kind": case["kind"],
            "payload": payload,
            "evaluator": {"focus": case["focus"], "relevant_refs": case["refs"],
                          "relevant_ids": [e.id for e in selected],
                          "background_is_not_answer_key": True},
            "retrieval_diagnostic": diagnostic,
            "production_route_diagnostic": production_route,
        })
    return {"format": FORMAT, "purpose": "real_person_development",
            "items": rows, "topic_counts": topics, "formal_holdout": False,
            "participant_answers_read": False, "api_requests": 0}


def plan(prepared):
    from decimal import Decimal
    rows = prepared["items"]
    size = [len(request_body(GENERATION_PROMPT, r["payload"])) for r in rows]
    # Bound the candidate by its actual field/character contract. JSON escaping
    # can use up to six bytes per character, plus container/field overhead.
    max_candidate_bytes = 6 * (600 + 4 * 200 + 200) + 2_000
    size += [len(request_body(REVIEW_PROMPT, r["payload"])) + max_candidate_bytes for r in rows]
    worst = sum((reservation(n) for n in size), Decimal(0))
    return {
        "model": MODEL, "questions": len(rows), "max_requests": len(rows) * 2,
        "evidence_per_question_max": 3,
        "evidence_mode": "人工选择相关确认资料，检索仅做本机诊断",
        "kind_counts": dict(Counter(r["kind"] for r in rows)),
        "uncapped_worst_case_reservation_cny": str(worst),
        "conservative_reservation_cap_cny": RUN_CAP,
        "budget_policy": "累计保守预留达到本轮上限即停止，项目累计上限仍为 ¥100",
        "data_scope": "12 道新宿舍开发题、每题最多三条本人确认依据及其模型候选",
        "local_storage": "真人相关依据与模型候选仅存本机仓库外，不读取本人自答",
        "api_data_terms": "输入输出可能用于改进服务，API 留存、删除与退出设置仍未明确",
        "live_authorization": "本轮待单独确认，旧 v23 授权已结束",
    }


def question_bundle(prepared):
    questions = [{"id": r["id"], "question": r["payload"]["question"]}
                 for r in prepared["items"]]
    return {"format": FORMAT, "questions_sha256": digest(questions), "questions": questions}


def prepare_to(directory=DEFAULT_DIRECTORY, *, retrieval_mode="not_run"):
    directory = external_directory(directory)
    if any((directory / name).exists() for name in FILES):
        raise FileExistsError("本轮准备材料已存在，不能覆盖")
    profile = profile_path()
    contract = validate_profile(profile)  # Reads only the confirmed profile database.
    entries = load_profile_entries(profile)
    provider = None
    if retrieval_mode == "vector":
        from local_reranker import load_local_retrieval_provider
        provider = load_local_retrieval_provider()
    prepared = assemble(entries, list_available_topics(profile),
                        provider=provider, retrieval_mode=retrieval_mode)
    if validate_profile(profile) != contract:
        raise ValueError("准备过程中画像发生变化")
    prepared.update(profile=contract, profile_path=str(profile),
                    code_sha256=code_hashes(), question_bundle=question_bundle(prepared))
    prepared["plan"] = plan(prepared)
    from v24_review import participant_page
    texts = {
        "preparation.json": json.dumps(prepared, ensure_ascii=False, indent=2),
        "本人作答.html": participant_page(prepared["question_bundle"]),
        "题目.md": "# 宿舍主题事件开发题\n\n请先独立作答，按现在真实想法回答，可说明不确定或跳过。\n\n"
                    + "\n\n".join(f"{q['id']}　{q['question']}"
                                   for q in prepared["question_bundle"]["questions"]),
        "运行摘要.json": json.dumps(prepared["plan"], ensure_ascii=False, indent=2),
    }
    directory.mkdir(parents=True, exist_ok=True)
    for name, text in texts.items():
        with (directory / name).open("x", encoding="utf-8") as output:
            output.write(text + "\n")
    return prepared


def verify_preparation(prepared):
    if prepared.get("format") != FORMAT or prepared.get("formal_holdout") is not False:
        raise ValueError("本轮开发材料格式不符")
    if prepared.get("code_sha256") != code_hashes():
        raise ValueError("开发代码已改变，请建立新的准备版本")
    profile = profile_path()
    if prepared.get("profile_path") != str(profile) or prepared.get("profile") != validate_profile(profile):
        raise ValueError("已确认画像版本发生变化")
    # Rebuild API inputs from confirmed sources. Edited JSON cannot add records.
    rebuilt = assemble(load_profile_entries(profile), prepared["topic_counts"])
    if ([{k: r[k] for k in ("id", "themes", "kind", "payload", "evaluator")}
         for r in prepared["items"]]
            != [{k: r[k] for k in ("id", "themes", "kind", "payload", "evaluator")}
                for r in rebuilt["items"]]):
        raise ValueError("准备材料与题目、确认依据不符")
    if prepared.get("question_bundle") != question_bundle(rebuilt):
        raise ValueError("本人作答材料题目不符")
