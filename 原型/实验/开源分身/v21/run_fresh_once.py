"""Preflight or execute the sealed v21 online profile-question run once."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

from freeze import FREEZE, HERE, ROOT, verify
from online_runner import (
    MAX_PROFILE_CALLS, RecordingAdapter, load_dataset, preflight, run_cases,
    sha256,
)
from seal_fresh import FRESH, SEAL


RESULT = HERE / "artifacts" / "profile-question-online-fresh-v21-summary.json"
LOCAL_APPDATA = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
MARKER = LOCAL_APPDATA / "DormAgent" / "v21_profile_question_online_once.marker"
ANSWERS = LOCAL_APPDATA / "DormAgent" / "v21_hanxu_profile_question_online_answers.json"
LEDGER = LOCAL_APPDATA / "DormAgent" / "stage_c_budget_ledger.json"
PROFILE = ROOT / "画像" / "人物" / "韩旭" / "画像库-v3-本人已确认.sqlite3"


def _verify_seal() -> dict:
    if not SEAL.is_file() or not FRESH.is_file():
        raise FileNotFoundError("v21 fresh seal or dataset is missing")
    seal = json.loads(SEAL.read_text(encoding="utf-8"))
    if (
        seal.get("format") != "v21-profile-question-online-fresh-seal-v1"
        or seal.get("one_shot") is not True
        or seal.get("code_freeze_sha256") != sha256(FREEZE)
        or seal.get("development_checks_sha256") != verify(FREEZE)["development_checks_sha256"]
        or seal.get("fresh_dataset_sha256") != sha256(FRESH)
        or seal.get("max_profile_api_calls") != MAX_PROFILE_CALLS
    ):
        raise ValueError("v21 fresh seal verification failed")
    return seal


def _outside_project(path: Path) -> Path:
    resolved = path.resolve()
    try:
        resolved.relative_to(ROOT.resolve())
    except ValueError:
        return resolved
    raise ValueError(f"answers must stay outside the project: {resolved}")


def _claim_marker(*, fresh_sha: str, freeze_sha: str, seal_sha: str) -> None:
    if MARKER.exists() or RESULT.exists():
        raise FileExistsError("v21 online fresh set was already consumed")
    MARKER.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(MARKER, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    payload = {
        "format": "v21-profile-question-online-marker-v1",
        "status": "consumed",
        "fresh_dataset_sha256": fresh_sha,
        "code_freeze_sha256": freeze_sha,
        "fresh_seal_sha256": seal_sha,
        "claimed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    with os.fdopen(descriptor, "w", encoding="utf-8") as output:
        output.write(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        output.flush()
        os.fsync(output.fileno())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--use-saved-key", action="store_true")
    args = parser.parse_args(argv)
    if not args.preflight and not args.live:
        print("mode=dry-run network_calls=0 profile_reads=0 key_reads=0")
        return 0
    verify(FREEZE)
    seal = _verify_seal()
    cases = load_dataset(FRESH)
    if args.preflight:
        checked = preflight(cases)
        print(
            f"preflight_passed={str(checked['passed']).lower()} total={checked['total']} "
            f"profile_cases={checked['profile_cases']} controls={checked['control_cases']} "
            "network_calls=0 profile_reads=0 key_reads=0"
        )
        return 0 if checked["passed"] else 1
    if not args.use_saved_key:
        raise ValueError("live requires --use-saved-key")
    answers_path = _outside_project(ANSWERS)
    if answers_path.exists():
        raise FileExistsError("local v21 answer archive already exists")

    from stage_c_formal_eval_hanxu_v3 import validate_profile
    import run_stage_c
    from local_credentials import SavedCredentialStore
    from local_reranker import load_local_retrieval_provider
    from deepseek_client import DeepSeekAdapter

    profile = validate_profile(PROFILE)
    provider = load_local_retrieval_provider()
    api_key = SavedCredentialStore().load()
    _claim_marker(
        fresh_sha=seal["fresh_dataset_sha256"],
        freeze_sha=sha256(FREEZE),
        seal_sha=sha256(SEAL),
    )
    with run_stage_c.frozen_readonly_copy(PROFILE) as entries:
        backend = DeepSeekAdapter(api_key, LEDGER, live_enabled=True)
        recorder = RecordingAdapter(backend)
        _raw, summary = run_cases(
            cases,
            entries,
            recorder,
            embedding_provider=provider,
            answers_path=answers_path,
        )

    result = {
        "format": "v21-profile-question-online-summary-v1",
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "fresh_dataset_sha256": sha256(FRESH),
        "seal_sha256": sha256(SEAL),
        "code_freeze_sha256": sha256(FREEZE),
        "profile_sha256": profile["sha256"],
        "profile_entry_count": profile["entry_count"],
        "profile_version": profile["version"],
        "max_profile_api_calls": MAX_PROFILE_CALLS,
        "profile_reads_for_live": 1,
        "participant_answer_file_reads": 0,
        "answers_in_project": False,
        "answers_sha256": summary["answers_sha256"],
        **summary,
    }
    RESULT.parent.mkdir(parents=True, exist_ok=True)
    temporary = RESULT.with_suffix(RESULT.suffix + ".tmp")
    temporary.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, RESULT)
    print(
        f"online_once=true total={result['total']} completed={result['completed']} "
        f"api_calls={result['api_calls']} profile_api_calls={result['profile_api_calls']} "
        f"control_api_calls={result['control_api_calls']} "
        f"all_requests_settled={str(result['all_requests_settled']).lower()}"
    )
    passed = (
        result["completed"] == result["total"]
        and result["api_calls"] <= MAX_PROFILE_CALLS
        and result["control_api_calls"] == 0
        and result["all_requests_settled"]
        and not result["fatal_error"]
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
