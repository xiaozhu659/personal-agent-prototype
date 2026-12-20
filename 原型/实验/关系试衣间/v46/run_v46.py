"""Generate the pure-offline v46 bounded-life and failure-reporting evidence."""

from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from typing import Any


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
PROJECT = RELATIONSHIP.parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import rehearsal  # noqa: E402


FREEZE_SCHEMA = "relationship-fitting-room-v46-offline-freeze-v1"
FREEZE_PATH = HERE / "artifacts" / "development-freeze-v1.json"
ARTIFACTS = HERE / "artifacts"


def canonical_sha256(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def source_hashes() -> dict[str, str]:
    paths = {
        "v46/bounded_life.py": HERE / "bounded_life.py",
        "v46/rehearsal.py": HERE / "rehearsal.py",
        "v46/run_v46.py": HERE / "run_v46.py",
        "v46/tests/test_v46.py": HERE / "tests" / "test_v46.py",
        "v45/adapters_v45.py": RELATIONSHIP / "v45" / "adapters_v45.py",
        "v45/evidence_vault.py": RELATIONSHIP / "v45" / "evidence_vault.py",
        "v45/execution_witness.py": RELATIONSHIP / "v45" / "execution_witness.py",
        "v45/fake_transport.py": RELATIONSHIP / "v45" / "fake_transport.py",
        "v45/live_archive.py": RELATIONSHIP / "v45" / "live_archive.py",
        "v45/live_case.py": RELATIONSHIP / "v45" / "live_case.py",
        "v45/run_v45.py": RELATIONSHIP / "v45" / "run_v45.py",
        "v45/artifacts/development-freeze-v1.json": (
            RELATIONSHIP / "v45" / "artifacts" / "development-freeze-v1.json"
        ),
        "v44/schema_preflight.py": RELATIONSHIP / "v44" / "schema_preflight.py",
        "v44/wire_fixtures.py": RELATIONSHIP / "v44" / "wire_fixtures.py",
        "v41/controlled_provider.py": RELATIONSHIP / "v41" / "controlled_provider.py",
        "v41/decision_contract.py": RELATIONSHIP / "v41" / "decision_contract.py",
        "v41/natural_adapters.py": RELATIONSHIP / "v41" / "natural_adapters.py",
        "v35/expression_contract.py": RELATIONSHIP / "v35" / "expression_contract.py",
        "v35/natural_adapters.py": RELATIONSHIP / "v35" / "natural_adapters.py",
        "v34/life_cases.py": RELATIONSHIP / "v34" / "life_cases.py",
        "v34/life_contracts.py": RELATIONSHIP / "v34" / "life_contracts.py",
        "v33/contracts.py": RELATIONSHIP / "v33" / "contracts.py",
        "v33/engine.py": RELATIONSHIP / "v33" / "engine.py",
        "v33/offline_provider.py": RELATIONSHIP / "v33" / "offline_provider.py",
    }
    return {
        name: hashlib.sha256(path.read_bytes()).hexdigest()
        for name, path in sorted(paths.items())
    }


def build_freeze() -> dict[str, Any]:
    freeze: dict[str, Any] = {
        "schema": FREEZE_SCHEMA,
        "scope": "pure offline bounded-life and truthful-reporting rehearsal",
        "source_case_id": "V34LIFE-A",
        "gate_rehearsal_decision_cap": 3,
        "normal_rehearsal_decision_cap": 8,
        "real_live_entry_enabled": False,
        "real_model_calls": 0,
        "saved_key_access": False,
        "real_profile_in_scope": False,
        "formal_holdout_in_scope": False,
        "source_hashes": source_hashes(),
    }
    freeze["freeze_sha256"] = canonical_sha256(freeze)
    return freeze


def verify_freeze(freeze: object) -> dict[str, Any]:
    if not isinstance(freeze, dict) or freeze.get("schema") != FREEZE_SCHEMA:
        raise RuntimeError("V46_FREEZE_INVALID")
    material = deepcopy(freeze)
    digest = material.pop("freeze_sha256", None)
    if digest != canonical_sha256(material):
        raise RuntimeError("V46_FREEZE_TAMPERED")
    if material.get("source_hashes") != source_hashes():
        raise RuntimeError("V46_FREEZE_DRIFT")
    if (
        material.get("real_live_entry_enabled") is not False
        or material.get("real_model_calls") != 0
        or material.get("saved_key_access") is not False
    ):
        raise RuntimeError("V46_BOUNDARY_INVALID")
    return {
        "ok": True,
        "freeze_sha256": digest,
        "source_file_count": len(material["source_hashes"]),
        "real_live_entry_enabled": False,
    }


def _write_new(path: Path, value: object) -> None:
    encoded = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(encoded)


def write_artifacts(output_dir: Path) -> dict[str, Any]:
    from tests.test_v46 import TestCipher

    output_dir.mkdir(parents=True, exist_ok=True)
    if any(output_dir.iterdir()):
        raise FileExistsError("v46 产物目录非空，不覆盖已有证据")
    with tempfile.TemporaryDirectory(prefix="v46-offline-") as temporary:
        root = Path(temporary)
        capped = rehearsal.run_bounded_rehearsal(
            root / "capped",
            cipher=TestCipher(),
            max_decisions=3,
        )
        normal = rehearsal.run_bounded_rehearsal(
            root / "normal",
            cipher=TestCipher(),
            max_decisions=8,
        )
        failure = rehearsal.run_failure_reporting_rehearsal(
            root / "failure",
            cipher=TestCipher(),
        )
    if not (
        capped["decision_cap_hit"] is True
        and normal["decision_cap_hit"] is False
        and normal["completed_planned_period"] is True
        and failure["decision_port_attempts"] == 2
        and failure["decision_model_review_accepted"] == 1
    ):
        raise RuntimeError("V46_REHEARSAL_ASSERTION_FAILED")
    freeze = build_freeze()
    verification = verify_freeze(freeze)
    _write_new(output_dir / "development-freeze-v1.json", freeze)
    _write_new(output_dir / "bounded-rehearsal-v1.json", {
        "freeze_sha256": freeze["freeze_sha256"],
        "cap_gate": capped,
        "normal_gate": normal,
    })
    _write_new(
        output_dir / "failure-reporting-rehearsal-v1.json",
        {
            "freeze_sha256": freeze["freeze_sha256"],
            "report": failure,
        },
    )
    return {
        "status": "offline_only",
        "freeze": verification,
        "cap_gate": {
            "decisions": capped["accepted_decisions"],
            "expressions": capped["accepted_expressions"],
            "calls": capped["external_model_calls_reported"],
            "cap_hit": capped["decision_cap_hit"],
        },
        "normal_gate": {
            "decisions": normal["accepted_decisions"],
            "expressions": normal["accepted_expressions"],
            "calls": normal["external_model_calls_reported"],
            "cap_hit": normal["decision_cap_hit"],
        },
        "failure_gate": {
            "attempts": failure["decision_port_attempts"],
            "model_review_accepted": failure[
                "decision_model_review_accepted"
            ],
            "host_committed_decisions": failure[
                "host_committed_decisions"
            ],
        },
        "real_model_calls": 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v46 纯离线有界生活与真实失败报告演练"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("plan")
    freeze = commands.add_parser("freeze")
    freeze.add_argument("--output", type=Path, default=FREEZE_PATH)
    offline = commands.add_parser("offline")
    offline.add_argument("--output-dir", type=Path, default=ARTIFACTS)
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            print(json.dumps({
                "scope": "pure offline",
                "real_live_entry_enabled": False,
                "real_model_calls": 0,
                "cap_gate_decisions": 3,
                "normal_gate_decisions": 8,
            }, ensure_ascii=False, indent=2))
            return 0
        if args.command == "freeze":
            value = build_freeze()
            _write_new(args.output, value)
            print(json.dumps(verify_freeze(value), ensure_ascii=False, indent=2))
            return 0
        summary = write_artifacts(args.output_dir)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    except Exception as error:
        print(json.dumps({
            "ok": False,
            "code": str(getattr(error, "code", str(error))),
        }, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
