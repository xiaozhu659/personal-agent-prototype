"""Run the v11 development chain with an exact offline transport."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
V8 = OPEN_AGENT / "v8"
V8B = OPEN_AGENT / "v8b"
V8C = OPEN_AGENT / "v8c"
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8))
sys.path.insert(0, str(V8B))
sys.path.insert(0, str(V8C))
sys.path.insert(0, str(HERE))

from deepseek_template_extractor import DeepSeekTemplateExtractionClient
from evaluate import DEFAULT_DEV_DATASET, evaluate_dataset
from experiment import load_dataset
from extraction import condition_templates_for_case_v11, load_records
from mock_transport import ExactFixtureTransport


DEFAULT_OUTPUT = HERE / "artifacts" / "model-extraction-dev-v11-mock.json"


def run(dataset_path: Path = DEFAULT_DEV_DATASET) -> dict:
    dataset_path = dataset_path.expanduser().resolve()
    raw = json.loads(dataset_path.read_text(encoding="utf-8"))
    data = load_dataset(
        dataset_path,
        expected_version=raw["version"],
        expected_purpose=raw["purpose"],
    )
    records_by_id = load_records(data["entries"])
    transport = ExactFixtureTransport(dataset_path)
    facts_by_case = {}
    with tempfile.TemporaryDirectory() as temp:
        client = DeepSeekTemplateExtractionClient(
            "offline-placeholder-not-a-key",
            Path(temp) / "offline-ledger.json",
            transport=transport,
            live_enabled=True,
        )
        for case in data["cases"]:
            facts_by_case[case["id"]] = client.extract(
                case["question"],
                case_id=case["id"],
                templates=condition_templates_for_case_v11(
                    case,
                    records_by_id,
                ),
            )
    report = evaluate_dataset(
        dataset_path,
        extracted_facts_by_case=facts_by_case,
        fact_source_label="offline_exact_fixture_transport",
    )
    report["runtime"].update(
        {
            "mock_transport_calls": len(transport.calls),
            "socket_opened": False,
            "api_key_used": False,
            "not_model_quality_evidence": True,
        }
    )
    return report


def main() -> int:
    output = DEFAULT_OUTPUT.resolve()
    if output.exists():
        raise FileExistsError(f"v11 mock report already exists: {output}")
    report = run()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 0 if report["summary"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
