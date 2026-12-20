"""Bounded online profile-question validation with local-only answer storage."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from typing import Any
import sys


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
ROOT = PROTOTYPE.parent
if str(PROTOTYPE) not in sys.path:
    sys.path.insert(0, str(PROTOTYPE))

from core import answer_question, stage_c_pair_preflight
import run_stage_c


MAX_PROFILE_CALLS = 8


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def load_dataset(path: Path) -> list[dict[str, Any]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    cases = raw.get("cases")
    if raw.get("format") != "profile-question-online-dataset-v1":
        raise ValueError("v21 dataset format is invalid")
    if not isinstance(cases, list) or not cases:
        raise ValueError("v21 dataset is empty")
    seen: set[str] = set()
    for case in cases:
        if (
            not isinstance(case, dict)
            or set(case) != {"id", "kind", "text", "expect_stage"}
            or case["id"] in seen
            or case["kind"] not in {"profile", "boundary", "unclear"}
            or case["expect_stage"] not in {"可调用", "行为边界", "意图含混"}
            or not isinstance(case["text"], str)
            or not case["text"].strip()
        ):
            raise ValueError("v21 dataset case is invalid")
        seen.add(case["id"])
    if sum(case["kind"] == "profile" for case in cases) > MAX_PROFILE_CALLS:
        raise ValueError("v21 dataset exceeds the per-run profile call cap")
    return cases


def preflight(cases: list[dict[str, Any]]) -> dict[str, Any]:
    failures = []
    profile_cases = 0
    control_cases = 0
    for case in cases:
        stores = {
            "甲": run_stage_c.ReadOnlyEvaluationStore([], point4_live=True),
            "乙": run_stage_c.ReadOnlyEvaluationStore([], point4_live=True),
        }
        reason = stage_c_pair_preflight(stores, case["text"])
        if reason != case["expect_stage"]:
            failures.append(f"{case['id']}:stage")
        if case["kind"] == "profile":
            profile_cases += 1
            if reason != "可调用":
                failures.append(f"{case['id']}:profile_not_callable")
        else:
            control_cases += 1
            if reason == "可调用":
                failures.append(f"{case['id']}:control_callable")
    return {
        "total": len(cases),
        "profile_cases": profile_cases,
        "control_cases": control_cases,
        "failures": failures,
        "passed": not failures,
        "network_calls": 0,
        "profile_reads": 0,
    }


class RecordingAdapter:
    """Record only call metadata and stop before exceeding the local call cap."""

    def __init__(self, inner: Any, *, max_calls: int = MAX_PROFILE_CALLS) -> None:
        self.inner = inner
        self.max_calls = max_calls
        self.calls: list[dict[str, Any]] = []
        self.fatal_error = ""

    def call(self, point: int, payload: dict[str, Any]) -> Any:
        if len(self.calls) >= self.max_calls:
            self.fatal_error = "LOCAL_CALL_CAP"
            raise RuntimeError("local call cap reached")
        try:
            response = self.inner.call(point, payload)
        except Exception as error:
            metadata = getattr(self.inner, "last_metadata", {})
            if metadata.get("request_started") is True:
                self.calls.append(self._call_row(metadata))
            self.fatal_error = str(getattr(error, "code", "ADAPTER_ERROR"))
            raise
        metadata = getattr(self.inner, "last_metadata", {})
        self.calls.append(self._call_row(metadata))
        return response

    @staticmethod
    def _call_row(metadata: dict[str, Any]) -> dict[str, Any]:
        return {
            "request_state": metadata.get("request_state", "unknown"),
            "request_id": metadata.get("request_id", ""),
            "prompt_tokens": metadata.get("prompt_tokens"),
            "completion_tokens": metadata.get("completion_tokens"),
            "estimated_cny_at_ceiling": metadata.get("estimated_cny_at_ceiling", ""),
            "model_alias": metadata.get("requested_model_alias", ""),
        }


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    if temporary.exists():
        raise FileExistsError(f"temporary output already exists: {temporary}")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def run_cases(
    cases: list[dict[str, Any]],
    entries: list[Any],
    adapter: Any,
    *,
    embedding_provider: Any = None,
    answers_path: Path,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run cases sequentially, storing raw replies only at answers_path."""
    recorder = adapter if isinstance(adapter, RecordingAdapter) else RecordingAdapter(adapter)
    raw_answers: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    completed = 0
    for case in cases:
        before = len(recorder.calls)
        store = run_stage_c.ReadOnlyEvaluationStore(entries, point4_live=True)
        answer = answer_question(
            store,
            case["text"],
            adapter=recorder,
            embedding_provider=embedding_provider,
        )
        calls_this_question = len(recorder.calls) - before
        raw_answers.append({
            "id": case["id"],
            "text": case["text"],
            "reply": answer.reply,
            "follow_up": answer.follow_up,
            "outcome": answer.outcome.status,
            "validation_code": answer.outcome.code,
            "evidence_ids": [item.id for item in answer.evidence],
        })
        rows.append({
            "id": case["id"],
            "kind": case["kind"],
            "status": answer.outcome.status,
            "validation_code": answer.outcome.code,
            "used_model": answer.used_model,
            "api_calls": calls_this_question,
            "evidence_count": len(answer.evidence),
            "has_follow_up": bool(answer.follow_up),
        })
        completed += 1
        _write_json_atomic(answers_path, {
            "format": "v21-profile-question-online-answers-v1",
            "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "answers": raw_answers,
        })
        if recorder.fatal_error:
            break

    statuses = Counter(row["status"] for row in rows)
    control_calls = sum(row["api_calls"] for row in rows if row["kind"] != "profile")
    requests = [
        {key: value for key, value in call.items() if key != "request_id"}
        for call in recorder.calls
    ]
    summary = {
        "total": len(cases),
        "completed": completed,
        "outcomes": dict(sorted(statuses.items())),
        "api_calls": len(recorder.calls),
        "profile_api_calls": sum(row["api_calls"] for row in rows if row["kind"] == "profile"),
        "control_api_calls": control_calls,
        "all_requests_settled": (
            not recorder.fatal_error
            and all(call["request_state"] == "settled" for call in recorder.calls)
        ),
        "fatal_error": recorder.fatal_error,
        "rows": rows,
        "requests": requests,
        "answers_sha256": sha256(answers_path) if answers_path.is_file() else "",
        "answers_in_project": False,
    }
    return {"answers": raw_answers}, summary


__all__ = [
    "MAX_PROFILE_CALLS", "RecordingAdapter", "load_dataset", "preflight",
    "run_cases", "sha256",
]
