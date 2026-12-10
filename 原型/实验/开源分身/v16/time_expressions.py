"""Optional Microsoft Recognizers Text adapter with explicit failure states."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


TIME_PARSE_AVAILABLE = "available"
TIME_PARSE_UNAVAILABLE = "unavailable"
TIME_PARSE_INVALID = "invalid"
TIME_PARSE_STATUSES = frozenset(
    {TIME_PARSE_AVAILABLE, TIME_PARSE_UNAVAILABLE, TIME_PARSE_INVALID}
)


class RecognizerParser(Protocol):
    def recognize(self, text: str) -> list[Any]: ...


@dataclass(frozen=True)
class ParsedTimeExpression:
    text: str
    char_start: int
    char_end: int
    resolution: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class TimeParseResult:
    status: str
    reason: str
    expressions: tuple[ParsedTimeExpression, ...] = ()
    parser_id: str = ""

    def __post_init__(self) -> None:
        if self.status not in TIME_PARSE_STATUSES:
            raise ValueError("invalid time parse status")

    @property
    def available(self) -> bool:
        return self.status == TIME_PARSE_AVAILABLE

    def as_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "reason": self.reason,
            "parser_id": self.parser_id,
            "expressions": [
                {
                    "text": item.text,
                    "char_start": item.char_start,
                    "char_end": item.char_end,
                    "resolution": dict(item.resolution),
                }
                for item in self.expressions
            ],
        }


@dataclass
class RecognizersTextAdapter:
    """Lazy adapter; importing or downloading a model never happens implicitly."""

    parser: RecognizerParser | None = None
    culture: str = "zh-cn"
    auto_discover: bool = True

    def _discover_parser(self) -> RecognizerParser | None:
        if not self.auto_discover:
            return None
        try:
            from recognizers_text import DateTimeRecognizer
        except Exception:
            return None
        try:
            return DateTimeRecognizer(self.culture)
        except Exception:
            return None

    @staticmethod
    def _resolution(row: Any) -> tuple[tuple[str, str], ...]:
        raw = getattr(row, "resolution", None)
        if not isinstance(raw, dict):
            return ()
        values: list[tuple[str, str]] = []
        for key, value in sorted(raw.items(), key=lambda item: str(item[0])):
            text_value = str(value)
            if len(text_value) > 300:
                text_value = text_value[:300]
            values.append((str(key), text_value))
        return tuple(values)

    def parse(self, text: str) -> TimeParseResult:
        if not isinstance(text, str) or not text.strip():
            return TimeParseResult(
                TIME_PARSE_INVALID,
                "text_empty",
                parser_id="microsoft-recognizers-text",
            )
        parser = self.parser or self._discover_parser()
        if parser is None:
            return TimeParseResult(
                TIME_PARSE_UNAVAILABLE,
                "recognizers_text_adapter_not_configured",
                parser_id="microsoft-recognizers-text",
            )
        try:
            rows = parser.recognize(text)
        except Exception:
            return TimeParseResult(
                TIME_PARSE_UNAVAILABLE,
                "recognizers_text_parse_error",
                parser_id="microsoft-recognizers-text",
            )
        if not isinstance(rows, list):
            return TimeParseResult(
                TIME_PARSE_INVALID,
                "recognizer_result_not_list",
                parser_id="microsoft-recognizers-text",
            )
        expressions: list[ParsedTimeExpression] = []
        for row in rows:
            try:
                start = int(getattr(row, "start"))
                end = int(getattr(row, "end"))
            except Exception:
                return TimeParseResult(
                    TIME_PARSE_INVALID,
                    "recognizer_span_invalid",
                    parser_id="microsoft-recognizers-text",
                )
            if start < 0 or end <= start or end > len(text):
                return TimeParseResult(
                    TIME_PARSE_INVALID,
                    "recognizer_span_out_of_bounds",
                    parser_id="microsoft-recognizers-text",
                )
            expressions.append(
                ParsedTimeExpression(
                    text=text[start:end],
                    char_start=start,
                    char_end=end,
                    resolution=self._resolution(row),
                )
            )
        return TimeParseResult(
            TIME_PARSE_AVAILABLE,
            "explicit_time_found" if expressions else "no_explicit_time_found",
            tuple(expressions),
            "microsoft-recognizers-text",
        )


__all__ = [
    "TIME_PARSE_AVAILABLE",
    "TIME_PARSE_INVALID",
    "TIME_PARSE_UNAVAILABLE",
    "ParsedTimeExpression",
    "RecognizerParser",
    "RecognizersTextAdapter",
    "TimeParseResult",
]
