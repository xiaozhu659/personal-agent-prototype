"""Project accepted v34 decisions from one v44 case into v35 expression cases."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
V35 = HERE.parent / "v35"
if str(V35) not in sys.path:
    sys.path.insert(0, str(V35))

import source_cases as v35_source  # noqa: E402
from expression_contract import (  # noqa: E402
    CASE_SCHEMA,
    ExpressionContractError,
    canonical_sha256,
    validate_case,
)


class ProjectionError(RuntimeError):
    pass


def project_single_case(
    *,
    case_id: str,
    report: object,
) -> list[dict[str, Any]]:
    checked = v35_source._checked_report(report)
    negotiations = {
        item.get("event_id"): item
        for item in checked["negotiations"]
    }
    cases: list[dict[str, Any]] = []
    for entry in checked["timeline"]:
        if entry.get("kind") != "public_decision":
            continue
        decision_id = entry.get("decision_id")
        negotiation = negotiations.get(entry.get("event_id"))
        if not isinstance(decision_id, str) or negotiation is None:
            raise ProjectionError("公开决定无法唯一映射到协商记录")
        decision = v35_source._find_public_decision(negotiation, entry)
        scenario = negotiation.get("scenario")
        if not isinstance(scenario, dict):
            raise ProjectionError("公开决定缺少场景")
        terms = deepcopy(decision.get("terms"))
        boundary = deepcopy(decision.get("boundary"))
        question = decision.get("question")
        action_type = decision.get("action")
        case = {
            "schema": CASE_SCHEMA,
            "case_id": f"V35X{len(cases) + 1:04d}",
            "source_case_id": case_id,
            "source_report_sha256": checked["report_sha256"],
            "event_id": entry.get("event_id"),
            "negotiation_id": entry.get("negotiation_id"),
            "source_decision_id": decision_id,
            "source_decision_digest": canonical_sha256(decision),
            "day": entry.get("day"),
            "minute": entry.get("minute"),
            "actor_id": decision.get("actor_id"),
            "actor_name": entry.get("actor_name"),
            "action_type": action_type,
            "title": scenario.get("title"),
            "resource": scenario.get("resource"),
            "terms": terms,
            "question": question,
            "boundary": boundary,
            "utterance_atoms": v35_source._utterance_atoms(
                action_type=action_type,
                title=scenario.get("title"),
                resource=scenario.get("resource"),
                terms=terms,
                question=question,
                boundary=boundary,
            ),
        }
        try:
            cases.append(validate_case(case))
        except ExpressionContractError as error:
            raise ProjectionError(
                f"{case.get('case_id')} 未通过 v35 表达合同: {error}"
            ) from error
    if not cases:
        raise ProjectionError("单个案例没有公开发言决定")
    return cases


__all__ = ["ProjectionError", "project_single_case"]
