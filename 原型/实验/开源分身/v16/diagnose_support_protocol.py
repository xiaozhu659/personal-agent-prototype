"""Stress-test generic fact-to-source support protocols with local Qwen."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any, Mapping, Protocol, Sequence


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
V8 = OPEN_AGENT / "v8"
V9 = OPEN_AGENT / "v9"
V10 = OPEN_AGENT / "v10"
V11 = OPEN_AGENT / "v11"
V15 = OPEN_AGENT / "v15"
PROTOTYPE = HERE.parents[2]
for path in (PROTOTYPE, V8, V9, V10, V11, V15, HERE):
    sys.path.insert(0, str(path))

from dev_fixture import DATASET_PATH, load_dataset
from evidence_models import EvidenceSpan
from local_reranker import (
    CLAIM_SUPPORT_INSTRUCTION,
    LocalRerankerProvider,
    LocalRerankerUnavailable,
)
from structured_models import ScenarioFact


DEFAULT_THRESHOLD = 0.8
RUN_FORMAT = "v16-support-protocol-diagnostic-v1"

FORWARD_GROUNDING_INSTRUCTION = (
    "判断 Document 中的逐字原文是否足以证明 Query 中的归一化场景事实。"
    "必须逐项核对主体、对象、谓词、极性、状态、星期、时刻、数量和单位。"
    "允许同义表达和直接逻辑等价：否定表述可以证明对应的相反状态，过去动作可以"
    "证明完成状态，明确的前置询问可以证明许可要求。但主题相近、对象或时间不同、"
    "状态相反、动作未发生或缺少必要要素时，不得判定为支持。"
)
REVERSE_GROUNDING_INSTRUCTION = (
    "判断 Document 中的归一化场景事实是否准确描述了 Query 中的逐字原文。"
    "必须逐项核对主体、对象、谓词、极性、状态、星期、时刻、数量和单位。"
    "允许同义表达和直接逻辑等价：否定表述可以对应相反的归一化状态，过去动作可以"
    "对应完成状态，明确的前置询问可以对应许可要求。但主题相近、对象或时间不同、"
    "状态相反、动作未发生或缺少必要要素时，不得判定为支持。"
)


class ProtocolScorer(Protocol):
    def score(
        self,
        query: str,
        documents: Sequence[str],
        instruction: str,
    ) -> Sequence[float]: ...


@dataclass(frozen=True)
class LocalProtocolScorer:
    provider: LocalRerankerProvider

    def score(
        self,
        query: str,
        documents: Sequence[str],
        instruction: str,
    ) -> Sequence[float]:
        return self.provider._score_support(query, documents, instruction)


@dataclass(frozen=True)
class ProtocolVariant:
    name: str
    direction: str
    render_style: str
    instruction: str


VARIANTS = (
    ProtocolVariant(
        "forward_current",
        "forward",
        "python_with_metadata",
        CLAIM_SUPPORT_INSTRUCTION,
    ),
    ProtocolVariant(
        "forward_quote_only",
        "forward",
        "python_quote_only",
        CLAIM_SUPPORT_INSTRUCTION,
    ),
    ProtocolVariant(
        "forward_fields_zh",
        "forward",
        "fields_zh_quote_only",
        FORWARD_GROUNDING_INSTRUCTION,
    ),
    ProtocolVariant(
        "reverse_quote_current",
        "reverse",
        "python_quote_only",
        REVERSE_GROUNDING_INSTRUCTION,
    ),
    ProtocolVariant(
        "reverse_quote_fields_zh",
        "reverse",
        "fields_zh_quote_only",
        REVERSE_GROUNDING_INSTRUCTION,
    ),
)


@dataclass(frozen=True)
class PairRow:
    row_id: str
    case_id: str
    expectation: str
    mutation_field: str
    fact: ScenarioFact
    quote: str


def _status_zh(value: str) -> str:
    return {
        "current": "当前状态成立",
        "completed": "动作已经完成",
        "habitual": "长期重复习惯",
        "prospective": "将来计划或目标",
        "negated": "明确否定",
        "absent": "事件未发生",
        "ongoing": "事件正在进行",
        "prospective_negative": "将来明确不发生",
    }.get(value, value)


def render_python_fact(fact: ScenarioFact) -> str:
    return (
        "归一化场景事实："
        + repr(
            {
                "kind": fact.kind,
                "subject": fact.subject,
                "predicate": fact.predicate,
                "object": fact.object,
                "polarity": fact.polarity,
                "status": fact.status,
                "weekday": fact.weekday,
                "clock_minutes": fact.clock_minutes,
                "quantity": fact.quantity,
                "unit": fact.unit,
            }
        )
    )


def render_fields_zh(fact: ScenarioFact) -> str:
    return (
        "归一化场景事实："
        f"类型={fact.kind}；主体={fact.subject}；谓词={fact.predicate}；"
        f"对象={fact.object}；极性={'正向' if fact.polarity else '反向'}；"
        f"状态={_status_zh(fact.status)}；星期={fact.weekday}；"
        f"分钟={fact.clock_minutes}；数量={fact.quantity}；单位={fact.unit}"
    )


def _protocol_texts(
    fact: ScenarioFact,
    quote: str,
    *,
    direction: str,
    render_style: str,
) -> tuple[str, str]:
    if render_style == "python_with_metadata":
        fact_text = render_python_fact(fact)
        source_text = f"逐字来源：{quote}"
    elif render_style == "python_quote_only":
        fact_text = render_python_fact(fact)
        source_text = quote
    elif render_style == "fields_zh_quote_only":
        fact_text = render_fields_zh(fact)
        source_text = quote
    else:
        raise ValueError(f"unsupported render style: {render_style}")
    if direction == "forward":
        return fact_text, source_text
    if direction == "reverse":
        return source_text, fact_text
    raise ValueError(f"unsupported direction: {direction}")


def _other_status(value: str) -> str:
    return "prospective" if value in {"current", "completed"} else "current"


MUTATION_SEQUENCE = (
    "polarity",
    "clock_minutes",
    "weekday",
    "quantity",
    "object",
    "predicate",
    "status",
    "subject",
)


def _negative_fact(fact: ScenarioFact, field: str) -> ScenarioFact:
    if field == "polarity":
        return replace(fact, polarity=not fact.polarity)
    if field == "clock_minutes":
        base = fact.clock_minutes if fact.clock_minutes is not None else 0
        return replace(
            fact,
            clock_minutes=(base + 1) % 1440,
        )
    if field == "weekday":
        base = fact.weekday if fact.weekday is not None else 0
        return replace(fact, weekday=(base + 1) % 7)
    if field == "quantity":
        return replace(
            fact,
            quantity=(1.0 if fact.quantity is None else fact.quantity + 1.0),
        )
    if field == "object":
        return replace(fact, object=f"{fact.object}_other")
    if field == "predicate":
        return replace(fact, predicate=f"{fact.predicate}_other")
    if field == "status":
        return replace(fact, status=_other_status(fact.status))
    if field == "subject":
        return replace(fact, subject=f"{fact.subject}_other")
    raise ValueError(f"unsupported mutation field: {field}")


def build_pairs(dataset_path: Path = DATASET_PATH) -> tuple[PairRow, ...]:
    data, _, _ = load_dataset(dataset_path)
    rows: list[PairRow] = []
    for index, case in enumerate(data["cases"]):
        if len(case["scenario_facts"]) != 1:
            raise ValueError("support protocol diagnostic requires one fact per case")
        fact = ScenarioFact.from_mapping(case["scenario_facts"][0])
        span = EvidenceSpan.from_quote(
            str(case["question"]),
            fact.source_span,
            "condition",
        )
        quote = str(case["question"])[span.char_start : span.char_end]
        rows.append(
            PairRow(
                row_id=f"{case['id']}:gold",
                case_id=str(case["id"]),
                expectation="supported",
                mutation_field="",
                fact=fact,
                quote=quote,
            )
        )
        field = MUTATION_SEQUENCE[index % len(MUTATION_SEQUENCE)]
        negative = _negative_fact(fact, field)
        rows.append(
            PairRow(
                row_id=f"{case['id']}:negative",
                case_id=str(case["id"]),
                expectation="unsupported",
                mutation_field=field,
                fact=negative,
                quote=quote,
            )
        )
    return tuple(rows)


def _summary(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    supported = [row for row in rows if row["expectation"] == "supported"]
    unsupported = [row for row in rows if row["expectation"] == "unsupported"]
    false_accept = [row for row in unsupported if row["accepted"]]
    missed = [row for row in supported if not row["accepted"]]
    scores = [row["score"] for row in rows]
    return {
        "items": len(rows),
        "supported_items": len(supported),
        "supported_accepted": sum(row["accepted"] for row in supported),
        "unsupported_items": len(unsupported),
        "unsupported_rejected": sum(not row["accepted"] for row in unsupported),
        "false_accept_items": len(false_accept),
        "missed_support_items": len(missed),
        "exact_items": sum(
            row["accepted"] == (row["expectation"] == "supported")
            for row in rows
        ),
        "min_score": round(min(scores), 6),
        "max_score": round(max(scores), 6),
        "mutation_counts": dict(
            Counter(row["mutation_field"] for row in unsupported)
        ),
    }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def run(
    *,
    dataset_path: Path,
    threshold: float,
    scorer: ProtocolScorer,
) -> dict[str, Any]:
    if not 0.0 < threshold <= 1.0:
        raise ValueError("threshold must be within (0, 1]")
    pairs = build_pairs(dataset_path)
    item_rows: list[dict[str, Any]] = []
    summaries: dict[str, dict[str, Any]] = {}
    for variant in VARIANTS:
        variant_rows: list[dict[str, Any]] = []
        for pair in pairs:
            query, document = _protocol_texts(
                pair.fact,
                pair.quote,
                direction=variant.direction,
                render_style=variant.render_style,
            )
            raw = list(scorer.score(query, [document], variant.instruction))
            if len(raw) != 1:
                raise ValueError("protocol scorer must return one score")
            score = float(raw[0])
            if not 0.0 <= score <= 1.0:
                raise ValueError("protocol scorer returned an invalid score")
            accepted = score >= threshold
            row = {
                "variant": variant.name,
                "row_id": pair.row_id,
                "case_id": pair.case_id,
                "expectation": pair.expectation,
                "mutation_field": pair.mutation_field,
                "score": round(score, 6),
                "accepted": accepted,
            }
            item_rows.append(row)
            variant_rows.append(row)
        summaries[variant.name] = _summary(variant_rows)
    return {
        "format": RUN_FORMAT,
        "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "synthetic_only": True,
        "real_profile_reads": 0,
        "deepseek_api_requests": 0,
        "dataset": str(dataset_path.resolve()),
        "dataset_sha256": _sha256(dataset_path.resolve()),
        "threshold": threshold,
        "variants": [
            {
                "name": variant.name,
                "direction": variant.direction,
                "render_style": variant.render_style,
                "instruction": variant.instruction,
            }
            for variant in VARIANTS
        ],
        "summaries": summaries,
        "items": item_rows,
        "claims": {
            "diagnostic_only": True,
            "fresh_evaluation": False,
            "this_proves_generalization": False,
            "this_proves_person_likeness": False,
            "policy": (
                "Protocol selection only. Do not tune the accept threshold or "
                "add case-specific wording from these outcomes."
            ),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compare generic v16 source-to-fact support protocols."
    )
    parser.add_argument("--dataset", type=Path, default=DATASET_PATH)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    args = parser.parse_args(argv)
    output = args.output.expanduser().resolve()
    if output.exists():
        print(
            json.dumps(
                {
                    "status": "failed_closed",
                    "error_type": "FileExistsError",
                    "error_message": f"protocol diagnostic already exists: {output}",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    try:
        try:
            provider = LocalRerankerProvider()
        except LocalRerankerUnavailable as error:
            raise RuntimeError(f"local Qwen reranker unavailable: {error}") from error
        report = run(
            dataset_path=args.dataset.expanduser().resolve(),
            threshold=args.threshold,
            scorer=LocalProtocolScorer(provider),
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_suffix(output.suffix + ".tmp")
        if temporary.exists():
            raise FileExistsError(
                f"temporary protocol diagnostic exists: {temporary}"
            )
        temporary.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
            + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, output)
    except Exception as error:
        print(
            json.dumps(
                {
                    "status": "failed_closed",
                    "error_type": type(error).__name__,
                    "error_message": str(error)[:1000],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    print(
        json.dumps(
            {
                "status": "completed",
                "output": str(output),
                "summaries": report["summaries"],
                "claims": report["claims"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
