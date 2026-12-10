"""Fail-closed validation for v8-style structured scene fixtures."""

from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import sys
import unicodedata
from typing import Any, Iterable


HERE = Path(__file__).resolve().parent
V8_DIR = HERE.parent / "v8"
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8_DIR))

from experiment import load_dataset
from structured_models import ScenarioFact


_CLOCK_24H_RE = re.compile(
    r"(?<!\d)(?P<hour>\d{1,2})[:：](?P<minute>\d{2})(?!\d)"
)
_CHINESE_INTEGER = r"[零〇一二两三四五六七八九十]{1,3}"
_CLOCK_TEXT_RE = re.compile(
    rf"(?P<period>凌晨|清晨|早上|上午|中午|下午|傍晚|晚上|夜里)?"
    rf"(?P<hour>\d{{1,2}}|{_CHINESE_INTEGER})(?:点|时)"
    rf"(?:(?P<special>一刻|三刻|半)|"
    rf"(?P<minute>\d{{1,2}}|{_CHINESE_INTEGER})(?:分)?)?"
)
_WEEKDAY_RE = re.compile(r"(?:周|星期|礼拜)(?P<weekday>[一二三四五六日天])")
_PERCENT_RE = re.compile(
    rf"百分之(?P<number>\d+(?:\.\d+)?|{_CHINESE_INTEGER})"
)
_ASCII_PERCENT_RE = re.compile(r"(?<!\d)(?P<number>\d+(?:\.\d+)?)\s*%")
_CHENG_RE = re.compile(rf"(?P<number>\d|{_CHINESE_INTEGER})成")
_FRACTION_RE = re.compile(
    rf"(?P<denominator>\d+|{_CHINESE_INTEGER})分之"
    rf"(?P<numerator>\d+|{_CHINESE_INTEGER})"
)
_CELSIUS_RE = re.compile(
    rf"(?P<number>-?\d+(?:\.\d+)?|"
    rf"{_CHINESE_INTEGER}(?:点[零〇一二两三四五六七八九]+)?)"
    rf"(?:摄氏度|℃|度)"
)
_PUNCTUATION_CATEGORIES = frozenset({"P", "Z"})


@dataclass(frozen=True)
class GuardIssue:
    code: str
    location: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "location": self.location,
            "message": self.message,
        }


class DatasetGuardError(ValueError):
    """Raised when a dataset is unsafe to use for evaluation."""

    def __init__(self, issues: Iterable[GuardIssue]):
        self.issues = tuple(issues)
        summary = "; ".join(
            f"{issue.location}: {issue.message}" for issue in self.issues
        )
        super().__init__(summary or "dataset guard failed")


def _normalize_match_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return re.sub(r"\s+", "", normalized)


def _normalize_question(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return "".join(
        character
        for character in normalized
        if unicodedata.category(character)[0]
        not in _PUNCTUATION_CATEGORIES
    )


_DIGITS = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}


def _parse_integer_token(token: str) -> int:
    text = unicodedata.normalize("NFKC", token).strip()
    if text.isdigit():
        return int(text)
    if not text or any(character not in "零〇一二两三四五六七八九十" for character in text):
        raise ValueError(f"unsupported Chinese integer: {token}")
    if "十" not in text:
        digits = [_DIGITS[character] for character in text]
        return int("".join(str(digit) for digit in digits))
    if text.count("十") != 1:
        raise ValueError(f"unsupported Chinese integer: {token}")
    tens_text, ones_text = text.split("十", 1)
    tens = 1 if not tens_text else _DIGITS[tens_text[-1]]
    ones = 0 if not ones_text else _DIGITS[ones_text[-1]]
    return tens * 10 + ones


def _clock_from_match(match: re.Match[str]) -> int | None:
    hour = _parse_integer_token(match.group("hour"))
    special = match.group("special")
    minute_text = match.group("minute")
    if special == "半":
        minute = 30
    elif special == "一刻":
        minute = 15
    elif special == "三刻":
        minute = 45
    elif minute_text:
        minute = _parse_integer_token(minute_text)
    else:
        minute = 0
    period = match.group("period")
    if (
        period is None
        and special is None
        and minute_text is None
        and hour <= 12
    ):
        # Without a day-part or minute marker, words such as "晚一点" are
        # too ambiguous to turn into a concrete clock value.
        return None
    if period in {"下午", "傍晚", "晚上", "夜里"} and hour < 12:
        hour += 12
    elif period in {"凌晨", "清晨"} and hour == 12:
        hour = 0
    elif period == "中午" and hour < 11:
        hour += 12
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        return None
    return hour * 60 + minute


def extract_clock_minutes(text: str) -> tuple[int, ...]:
    """Extract explicit clock values without inferring an unstated time."""
    normalized = unicodedata.normalize("NFKC", text)
    values = [
        int(match.group("hour")) * 60 + int(match.group("minute"))
        for match in _CLOCK_24H_RE.finditer(normalized)
    ]
    for match in _CLOCK_TEXT_RE.finditer(normalized):
        value = _clock_from_match(match)
        if value is not None:
            values.append(value)
    return tuple(dict.fromkeys(values))


def extract_weekday(text: str) -> int | None:
    match = _WEEKDAY_RE.search(unicodedata.normalize("NFKC", text))
    if not match:
        return None
    return {
        "一": 0,
        "二": 1,
        "三": 2,
        "四": 3,
        "五": 4,
        "六": 5,
        "日": 6,
        "天": 6,
    }[match.group("weekday")]


def _clock_mention_spans(text: str) -> tuple[tuple[int, int], ...]:
    spans = [
        (match.start(), match.end())
        for match in _CLOCK_24H_RE.finditer(text)
    ]
    spans.extend(
        (match.start(), match.end())
        for match in _CLOCK_TEXT_RE.finditer(text)
        if _clock_from_match(match) is not None
    )
    return tuple(dict.fromkeys(sorted(spans)))


def _weekday_mention_spans(text: str) -> tuple[tuple[int, int], ...]:
    return tuple(
        (match.start(), match.end())
        for match in _WEEKDAY_RE.finditer(text)
    )


def _quantity_mention_spans(text: str, unit: str) -> tuple[tuple[int, int], ...]:
    patterns = {
        "fraction": (_PERCENT_RE, _ASCII_PERCENT_RE, _CHENG_RE, _FRACTION_RE),
        "celsius": (_CELSIUS_RE,),
    }.get(unit, ())
    return tuple(
        (match.start(), match.end())
        for pattern in patterns
        for match in pattern.finditer(text)
    )


def _expand_source_span(
    question: str,
    source_span: str,
    mention_spans: tuple[tuple[int, int], ...],
) -> str:
    """Include one unambiguous requested-field phrase in a literal source span."""
    if not source_span or source_span not in question:
        return source_span
    start = question.index(source_span)
    end = start + len(source_span)
    unique_spans = tuple(dict.fromkeys(mention_spans))
    if len(unique_spans) != 1:
        return source_span
    mention_start, mention_end = unique_spans[0]
    if mention_start <= start and end <= mention_end:
        return source_span
    if mention_end <= start:
        return question[mention_start:end]
    if mention_start >= end:
        return question[start:mention_end]
    return source_span


def canonicalize_fact_from_scene(
    question: str,
    fact: ScenarioFact,
    *,
    requested_fields: Iterable[str],
) -> ScenarioFact:
    """Normalize explicit source values without consulting condition thresholds."""
    requested = frozenset(requested_fields)
    source_span = fact.source_span.strip()
    updates: dict[str, object] = {}
    if source_span and source_span in question:
        source_weekday = extract_weekday(source_span)
        if source_weekday is not None:
            updates["weekday"] = source_weekday
        elif "weekday" in requested and fact.weekday is None:
            expanded = _expand_source_span(
                question,
                source_span,
                _weekday_mention_spans(question),
            )
            source_weekday = extract_weekday(expanded)
            if source_weekday is not None:
                source_span = expanded
                updates["weekday"] = source_weekday

        source_clocks = extract_clock_minutes(source_span)
        if len(source_clocks) == 1:
            updates["clock_minutes"] = source_clocks[0]
        elif "clock_minutes" in requested and not source_clocks:
            expanded = _expand_source_span(
                question,
                source_span,
                _clock_mention_spans(question),
            )
            source_clocks = extract_clock_minutes(expanded)
            if len(source_clocks) == 1:
                source_span = expanded
                updates["clock_minutes"] = source_clocks[0]

        if fact.unit == "fraction":
            source_quantity = _extract_fraction(source_span)
            if source_quantity is not None:
                updates["quantity"] = source_quantity
            elif "quantity" in requested and fact.quantity is None:
                expanded = _expand_source_span(
                    question,
                    source_span,
                    _quantity_mention_spans(question, fact.unit),
                )
                source_quantity = _extract_fraction(expanded)
                if source_quantity is not None:
                    source_span = expanded
                    updates["quantity"] = source_quantity

    return replace(fact, source_span=source_span, **updates)


def _extract_fraction(text: str) -> float | None:
    normalized = unicodedata.normalize("NFKC", text)
    for pattern, scale in (
        (_PERCENT_RE, 0.01),
        (_ASCII_PERCENT_RE, 0.01),
        (_CHENG_RE, 0.1),
    ):
        match = pattern.search(normalized)
        if match:
            return _parse_integer_token(match.group("number")) * scale
    match = _FRACTION_RE.search(normalized)
    if not match:
        return None
    denominator = _parse_integer_token(match.group("denominator"))
    numerator = _parse_integer_token(match.group("numerator"))
    if denominator == 0:
        return None
    return numerator / denominator


def _extract_celsius(text: str) -> float | None:
    match = _CELSIUS_RE.search(unicodedata.normalize("NFKC", text))
    if not match:
        return None
    raw = match.group("number")
    if "." in raw or raw.startswith("-"):
        return float(raw)
    if "点" in raw:
        integer_text, fraction_text = raw.split("点", 1)
        integer = _parse_integer_token(integer_text)
        fraction_digits = "".join(
            str(_DIGITS[character]) for character in fraction_text
        )
        return float(f"{integer}.{fraction_digits}")
    return float(_parse_integer_token(raw))


def _quantity_issue(
    fact: ScenarioFact,
    source_span: str,
    location: str,
) -> GuardIssue | None:
    if fact.unit == "fraction":
        parsed = _extract_fraction(source_span)
    elif fact.unit == "celsius":
        parsed = _extract_celsius(source_span)
    else:
        return None
    if parsed is None:
        if fact.quantity is not None:
            return GuardIssue(
                "quantity_without_source",
                location,
                f"quantity {fact.quantity} {fact.unit} has no matching source value",
            )
        return None
    if fact.quantity is None:
        return GuardIssue(
            "quantity_missing",
            location,
            f"source contains {parsed} {fact.unit} but quantity is missing",
        )
    if abs(fact.quantity - parsed) > 1e-6:
        return GuardIssue(
            "quantity_mismatch",
            location,
            f"source quantity {parsed} does not match structured {fact.quantity}",
        )
    return None


def _status_issue(
    fact: ScenarioFact,
    source_span: str,
    location: str,
) -> GuardIssue | None:
    if fact.kind != "event":
        return None
    prospective = any(
        cue in source_span
        for cue in ("想", "准备", "打算", "计划", "将要", "即将", "还没")
    )
    completed = any(cue in source_span for cue in ("已经", "刚刚", "刚"))
    if prospective and completed:
        return GuardIssue(
            "ambiguous_event_status",
            location,
            "source contains both prospective and completed cues",
        )
    if prospective and fact.status == "completed":
        return GuardIssue(
            "event_status_mismatch",
            location,
            "source is prospective but structured status is completed",
        )
    if completed and fact.status == "prospective":
        return GuardIssue(
            "event_status_mismatch",
            location,
            "source is completed but structured status is prospective",
        )
    if completed and fact.status == "current":
        return GuardIssue(
            "event_status_mismatch",
            location,
            "source is completed but structured status is current",
        )
    return None


def validate_fact_source(
    question: str,
    fact: ScenarioFact,
    *,
    location: str,
) -> tuple[GuardIssue, ...]:
    """Check that one extracted fact is bound to the supplied scene text."""
    issues: list[GuardIssue] = []
    source_span = fact.source_span.strip()
    if not source_span:
        return (
            GuardIssue(
                "source_span_missing",
                location,
                "scenario fact must include a source span",
            ),
        )
    if _normalize_match_text(source_span) not in _normalize_match_text(question):
        issues.append(
            GuardIssue(
                "source_span_not_in_question",
                location,
                "source span is not a literal part of the scene question",
            )
        )

    source_clocks = extract_clock_minutes(source_span)
    if fact.clock_minutes is None and source_clocks:
        issues.append(
            GuardIssue(
                "clock_missing",
                location,
                f"source contains clock values {source_clocks} but clock_minutes is missing",
            )
        )
    elif fact.clock_minutes is not None and not source_clocks:
        issues.append(
            GuardIssue(
                "clock_without_source",
                location,
                f"clock_minutes {fact.clock_minutes} has no explicit source time",
            )
        )
    elif fact.clock_minutes is not None and fact.clock_minutes not in source_clocks:
        issues.append(
            GuardIssue(
                "clock_mismatch",
                location,
                f"source clock values {source_clocks} do not match "
                f"structured {fact.clock_minutes}",
            )
        )

    source_weekday = extract_weekday(source_span)
    if fact.weekday is None and source_weekday is not None:
        issues.append(
            GuardIssue(
                "weekday_missing",
                location,
                f"source weekday {source_weekday} is missing from structured fact",
            )
        )
    elif (
        fact.weekday is not None
        and source_weekday is not None
        and fact.weekday != source_weekday
    ):
        issues.append(
            GuardIssue(
                "weekday_mismatch",
                location,
                f"source weekday {source_weekday} does not match "
                f"structured {fact.weekday}",
            )
        )

    quantity_issue = _quantity_issue(fact, source_span, location)
    if quantity_issue:
        issues.append(quantity_issue)
    status_issue = _status_issue(fact, source_span, location)
    if status_issue:
        issues.append(status_issue)
    return tuple(issues)


def _load_questions_from_json(path: Path) -> Iterable[tuple[str, str]]:
    data = json.loads(path.read_text(encoding="utf-8"))

    def walk(value: Any, pointer: str) -> Iterable[tuple[str, str]]:
        if isinstance(value, dict):
            question = value.get("question")
            item_id = value.get("id")
            if isinstance(question, str) and question.strip():
                label = f"{path}::{item_id or pointer}"
                yield label, question
            for key, child in value.items():
                if key == "question":
                    continue
                yield from walk(child, f"{pointer}/{key}")
        elif isinstance(value, list):
            for index, child in enumerate(value, 1):
                yield from walk(child, f"{pointer}/{index}")

    yield from walk(data, "$")


def _iter_comparison_questions(
    paths: Iterable[Path],
) -> Iterable[tuple[str, str]]:
    for path in paths:
        if path.is_dir():
            for child in sorted(path.rglob("*.json")):
                yield from _load_questions_from_json(child)
        else:
            yield from _load_questions_from_json(path)


def _reuse_issues(
    cases: list[dict[str, Any]],
    comparison_paths: Iterable[Path],
    similarity_threshold: float,
) -> list[GuardIssue]:
    comparison = tuple(comparison_paths)
    if not comparison:
        return []
    retired = tuple(_iter_comparison_questions(comparison))
    issues: list[GuardIssue] = []
    for case in cases:
        case_id = str(case["id"])
        question = _normalize_question(str(case["question"]))
        for retired_label, retired_question in retired:
            normalized_retired = _normalize_question(retired_question)
            if question == normalized_retired:
                issues.append(
                    GuardIssue(
                        "retired_question_reuse",
                        f"{case_id}.question",
                        f"question exactly reuses {retired_label}",
                    )
                )
                continue
            similarity = SequenceMatcher(
                None,
                question,
                normalized_retired,
                autojunk=False,
            ).ratio()
            if similarity >= similarity_threshold:
                issues.append(
                    GuardIssue(
                        "retired_question_near_reuse",
                        f"{case_id}.question",
                        f"similarity {similarity:.3f} with {retired_label}",
                    )
                )
    return issues


def audit_dataset(
    dataset_path: Path,
    *,
    comparison_paths: Iterable[Path] = (),
    similarity_threshold: float = 0.9,
) -> dict[str, Any]:
    """Audit a v8-style dataset before any model or condition evaluation."""
    if not 0.0 < similarity_threshold <= 1.0:
        raise ValueError("similarity threshold must be within (0, 1]")
    resolved_dataset_path = dataset_path.resolve()
    comparison = tuple(
        dict.fromkeys(
            path.resolve()
            for path in comparison_paths
            if path.resolve() != resolved_dataset_path
        )
    )
    raw = json.loads(resolved_dataset_path.read_text(encoding="utf-8"))
    version = raw.get("version")
    purpose = raw.get("purpose")
    if not isinstance(version, str) or not isinstance(purpose, str):
        raise DatasetGuardError(
            (
                GuardIssue("dataset_metadata", "$", "version and purpose are required"),
            )
        )
    data = load_dataset(
        resolved_dataset_path,
        expected_version=version,
        expected_purpose=purpose,
    )

    issues: list[GuardIssue] = []
    for case in data["cases"]:
        case_id = str(case["id"])
        question = str(case["question"])
        for fact_index, row in enumerate(case["scenario_facts"]):
            fact = ScenarioFact.from_mapping(row)
            issues.extend(
                validate_fact_source(
                    question,
                    fact,
                    location=f"{case_id}.scenario_facts[{fact_index}]",
                )
            )
    issues.extend(
        _reuse_issues(
            data["cases"],
            comparison,
            similarity_threshold,
        )
    )
    if issues:
        raise DatasetGuardError(issues)
    return {
        "ok": True,
        "dataset": str(resolved_dataset_path),
        "version": data["version"],
        "cases": len(data["cases"]),
        "condition_probes": len(data["condition_probes"]),
        "entry_count": len(data["entries"]),
        "source_bound_facts": sum(
            len(case["scenario_facts"]) for case in data["cases"]
        ),
        "similarity_threshold": similarity_threshold,
        "comparison_sources": [str(path) for path in comparison],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument(
        "--compare",
        type=Path,
        action="append",
        default=[],
        help="Retired dataset or directory used only for duplicate detection.",
    )
    parser.add_argument("--similarity-threshold", type=float, default=0.9)
    args = parser.parse_args(argv)
    try:
        report = audit_dataset(
            args.dataset.resolve(),
            comparison_paths=tuple(path.resolve() for path in args.compare),
            similarity_threshold=args.similarity_threshold,
        )
    except DatasetGuardError as error:
        print(
            json.dumps(
                {
                    "ok": False,
                    "issues": [issue.as_dict() for issue in error.issues],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
