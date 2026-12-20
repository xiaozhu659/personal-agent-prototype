"""Diagnostic: run the zero-API audit over every scene retrieval accepts.

The v28/v22 payload helper only admits entries whose scene is the exact dorm
string. The retrieval layer itself also admits the general scene. This script
keeps the safety checks but clones general-scene records to the dorm string
only while asking evidence_payload whether they are safe to send. It never
prints or stores profile content in the repository.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
V30 = HERE.parent
PROTOTYPE = V30.parents[2]
PROJECT = PROTOTYPE.parent
for directory in (PROTOTYPE, V30):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from profile_fields import SCENE
from stage_c_formal_eval_hanxu_v3 import profile_path, validate_profile
from topic_profile import load_profile_entries
import v30_prepare as prep
from v30_cases import CASES, cases_sha256, validate_cases


SUMMARY_FORMAT = "v30-retrieval-all-scenes-summary-v1"


def write_new(path, value):
    with Path(path).open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--private-out",
        type=Path,
        default=prep.DEFAULT_DIRECTORY / "retrieval-audit-all-scenes-v2.private.json",
    )
    parser.add_argument(
        "--summary-out",
        type=Path,
        default=V30 / "artifacts" / "retrieval-audit-all-scenes-v2.json",
    )
    args = parser.parse_args(argv)

    prep.external_directory(args.private_out.parent)
    project = PROJECT.resolve()
    summary_target = Path(args.summary_out).absolute().resolve()
    if project not in summary_target.parents:
        raise ValueError("公开聚合汇总必须位于项目内")
    if args.private_out.exists() or summary_target.exists():
        raise FileExistsError("全场景审计输出已存在，不覆盖")

    profile = profile_path()
    contract = validate_profile(profile)
    entries = load_profile_entries(profile)
    # Only the in-memory validation probe changes scene. The actual retrieval
    # input below retains 通用 so search_entries_traced can evaluate it.
    safe_probe = [
        replace(entry, scene=SCENE)
        if entry.scene == "通用" else entry
        for entry in entries
    ]
    safe, rejected = prep.safe_profile_entries(safe_probe)
    safe_ids = {entry.id for entry in safe}
    retrieval_entries = [
        entry for entry in entries if entry.id in safe_ids
    ]
    if len(retrieval_entries) != len(safe):
        raise ValueError("全场景安全过滤映射不一致")

    validate_cases(CASES)
    anchors = prep.resolve_anchors(CASES, retrieval_entries)
    keyword = prep.audit_mode(CASES, anchors, retrieval_entries, "keyword")
    from local_reranker import load_local_retrieval_provider
    provider = load_local_retrieval_provider()
    vector = prep.audit_mode(
        CASES, anchors, retrieval_entries, "vector", provider
    )
    key_hits, vec_hits = keyword["_hit_keys"], vector["_hit_keys"]
    comparison = {
        "anchor_hit_both": len(key_hits & vec_hits),
        "anchor_hit_keyword_only": len(key_hits - vec_hits),
        "anchor_hit_vector_only": len(vec_hits - key_hits),
        "anchor_hit_neither": (
            keyword["summary"]["anchor_occurrences"] - len(key_hits | vec_hits)
        ),
    }
    public = {
        "format": SUMMARY_FORMAT,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "api_requests": 0,
        "external_model_calls": 0,
        "local_models_used": ["Qwen3-Embedding", "Qwen3-Reranker"],
        "formal_holdout": False,
        "cases_sha256": cases_sha256(CASES),
        "code_sha256": prep.digest(prep.code_hashes()),
        "diagnostic_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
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
        "format": "v30-retrieval-all-scenes-private-v1",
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
    public["generated_at"] = datetime.now(timezone.utc).isoformat()
    public["scope"] = (
        "真实确认画像上的全场景检索诊断；包含检索器允许的宿舍与通用场景，"
        "锚点是人工已有背景，不是穷尽金标准，未锚定返回项不等于错误。"
    )
    public["safe_entry_population"] = len(retrieval_entries)
    public["filtered_out_counts"] = rejected
    public["population_policy"] = "retrieval_allows_dorm_and_general"
    private["scope"] = public["scope"]
    private["safe_entry_population"] = len(retrieval_entries)
    private["filtered_out_counts"] = rejected
    private["population_policy"] = public["population_policy"]

    args.private_out.parent.mkdir(parents=True, exist_ok=True)
    summary_target.parent.mkdir(parents=True, exist_ok=True)
    write_new(args.private_out, private)
    write_new(summary_target, public)
    print(json.dumps({
        "format": public["format"],
        "safe_entry_population": public["safe_entry_population"],
        "api_requests": 0,
        "keyword": public["modes"]["keyword"]["summary"],
        "vector": public["modes"]["vector"]["summary"],
        "comparison": public["mode_comparison"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
