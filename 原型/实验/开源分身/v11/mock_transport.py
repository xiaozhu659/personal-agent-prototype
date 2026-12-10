"""Deterministic offline transport for exercising the real extraction adapter."""

from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
V8 = OPEN_AGENT / "v8"
V8B = OPEN_AGENT / "v8b"
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8))
sys.path.insert(0, str(V8B))

from deepseek_client import MODEL
from experiment import load_dataset
from structured_models import ScenarioFact


class ExactFixtureTransport:
    """Serve only fixture facts; it never opens a socket."""

    def __init__(self, dataset_path: Path):
        data = load_dataset(
            dataset_path,
            expected_version=str(
                json.loads(dataset_path.read_text(encoding="utf-8"))["version"]
            ),
            expected_purpose=str(
                json.loads(dataset_path.read_text(encoding="utf-8"))["purpose"]
            ),
        )
        self.facts_by_question = {
            case["question"]: tuple(
                ScenarioFact.from_mapping(row)
                for row in case["scenario_facts"]
            )
            for case in data["cases"]
        }
        self.calls: list[tuple[str, bytes, dict[str, str], int]] = []

    def post(
        self,
        url: str,
        body: bytes,
        headers: dict[str, str],
        timeout: int,
    ) -> bytes:
        self.calls.append((url, body, dict(headers), timeout))
        request = json.loads(body)
        payload = json.loads(request["messages"][1]["content"])
        scene = payload["scene"]
        templates = payload["condition_templates"]
        facts = self.facts_by_question.get(scene)
        if facts is None:
            raise ValueError("offline transport received an unknown scene")
        results: list[dict[str, Any]] = []
        for index, template in enumerate(templates):
            matching = [
                fact
                for fact in facts
                if fact.kind == template["kind"]
                and fact.subject == template["subject"]
                and fact.predicate == template["predicate"]
                and fact.unit == template["unit"]
            ]
            results.append(
                {
                    "template_index": index,
                    "observed": bool(matching),
                    "facts": [asdict(fact) for fact in matching],
                }
            )
        content = json.dumps(
            {"template_results": results},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        return json.dumps(
            {
                "model": MODEL,
                "system_fingerprint": "offline-exact-fixture",
                "choices": [
                    {
                        "message": {"content": content},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": min(len(body), 2048),
                    "completion_tokens": min(len(content), 512),
                },
            },
            ensure_ascii=False,
        ).encode("utf-8")
