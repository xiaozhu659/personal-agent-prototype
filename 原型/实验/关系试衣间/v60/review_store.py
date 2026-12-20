"""Local human-review persistence for the relationship fitting room.

Review notes are deliberately stored outside the sealed simulation archive.
They are subjective product evidence, not model output, and never mutate a
case or its audit chain.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Iterable, Mapping


SCHEMA = "relationship-fitting-room-v60-human-review-v1"
EXPORT_SCHEMA = "relationship-fitting-room-v60-human-review-export-v1"
VERDICTS = ("accepted", "uncertain", "rejected", "unreviewed")
CRITERIA = (
    "facts_boundaries",
    "autonomy",
    "bubble_fidelity",
    "personal_acceptance",
)
CRITERION_VALUES = ("pass", "concern", "reject", "not_assessed")
MAX_NOTE_LENGTH = 2000
CASE_ID = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,79}$")
ENTRY_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{1,99}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")


class ReviewError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def default_review_database_path() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / ".dormagent"
    # v60 keeps the v58 local review store so existing human notes survive.
    return base / "DormAgent" / "relationship-fitting-room-human-review-v58.sqlite3"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00",
        "Z",
    )


def _exact_text(
    value: Any,
    *,
    field: str,
    maximum: int,
    allow_empty: bool = False,
) -> str:
    if not isinstance(value, str):
        raise ReviewError("REVIEW_FIELD_INVALID", f"{field} 必须是字符串")
    checked = value.strip()
    if (not checked and not allow_empty) or len(checked) > maximum:
        raise ReviewError(
            "REVIEW_FIELD_INVALID",
            f"{field} 为空或超过 {maximum} 字",
        )
    if any(ord(char) < 32 and char not in "\n\t" for char in checked):
        raise ReviewError("REVIEW_FIELD_INVALID", f"{field} 含控制字符")
    return checked


def _criteria(value: Any) -> dict[str, str]:
    if not isinstance(value, Mapping) or set(value) != set(CRITERIA):
        raise ReviewError(
            "REVIEW_CRITERIA_INVALID",
            "四项人工判断必须完整且只能使用固定字段",
        )
    checked: dict[str, str] = {}
    for key in CRITERIA:
        item = value.get(key)
        if item not in CRITERION_VALUES:
            raise ReviewError(
                "REVIEW_CRITERIA_INVALID",
                f"{key} 不在允许值内",
            )
        checked[key] = item
    return checked


def normalize_review(value: Mapping[str, Any]) -> dict[str, Any]:
    expected = {
        "case_id",
        "entry_id",
        "artifact_sha256",
        "entry_sha256",
        "verdict",
        "criteria",
        "note",
    }
    if not isinstance(value, Mapping) or set(value) != expected:
        raise ReviewError(
            "REVIEW_FIELDS_INVALID",
            "审阅记录字段与固定合同不一致",
        )
    case_id = value["case_id"]
    entry_id = value["entry_id"]
    if not isinstance(case_id, str) or not CASE_ID.fullmatch(case_id):
        raise ReviewError("REVIEW_CASE_ID_INVALID", "案例编号无效")
    if not isinstance(entry_id, str) or not ENTRY_ID.fullmatch(entry_id):
        raise ReviewError("REVIEW_ENTRY_ID_INVALID", "时间线条目编号无效")
    for key in ("artifact_sha256", "entry_sha256"):
        item = value[key]
        if not isinstance(item, str) or not SHA256.fullmatch(item):
            raise ReviewError(
                "REVIEW_DIGEST_INVALID",
                f"{key} 必须是 64 位小写 SHA-256",
            )
    verdict = value["verdict"]
    if verdict not in VERDICTS:
        raise ReviewError("REVIEW_VERDICT_INVALID", "总体结论无效")
    criteria = _criteria(value["criteria"])
    note = _exact_text(
        value["note"],
        field="note",
        maximum=MAX_NOTE_LENGTH,
        allow_empty=True,
    )
    if verdict == "unreviewed":
        if note:
            raise ReviewError(
                "REVIEW_CLEAR_FIELDS_INVALID",
                "清除审阅时备注必须为空",
            )
        if any(item != "not_assessed" for item in criteria.values()):
            raise ReviewError(
                "REVIEW_CLEAR_FIELDS_INVALID",
                "清除审阅时四项判断必须为未评估",
            )
    return {
        "case_id": case_id,
        "entry_id": entry_id,
        "artifact_sha256": value["artifact_sha256"],
        "entry_sha256": value["entry_sha256"],
        "verdict": verdict,
        "criteria": criteria,
        "note": note,
    }


class ReviewStore:
    """SQLite store with replaceable current verdicts and revision counters."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else default_review_database_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.path), timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection

    def _initialize(self) -> None:
        connection = self._connect()
        try:
            with connection:
                connection.executescript(
                    """
                CREATE TABLE IF NOT EXISTS human_reviews (
                    case_id TEXT NOT NULL,
                    entry_id TEXT NOT NULL,
                    artifact_sha256 TEXT NOT NULL,
                    entry_sha256 TEXT NOT NULL,
                    verdict TEXT NOT NULL CHECK (
                        verdict IN ('accepted', 'uncertain', 'rejected')
                    ),
                    facts_boundaries TEXT NOT NULL,
                    autonomy TEXT NOT NULL,
                    bubble_fidelity TEXT NOT NULL,
                    personal_acceptance TEXT NOT NULL,
                    note TEXT NOT NULL,
                    revision INTEGER NOT NULL CHECK (revision >= 1),
                    first_reviewed_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (case_id, entry_id)
                );
                CREATE INDEX IF NOT EXISTS human_reviews_updated
                    ON human_reviews(updated_at DESC);
                """
                )
        finally:
            connection.close()

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "case_id": row["case_id"],
            "entry_id": row["entry_id"],
            "artifact_sha256": row["artifact_sha256"],
            "entry_sha256": row["entry_sha256"],
            "verdict": row["verdict"],
            "criteria": {
                key: row[key]
                for key in CRITERIA
            },
            "note": row["note"],
            "revision": row["revision"],
            "first_reviewed_at": row["first_reviewed_at"],
            "updated_at": row["updated_at"],
        }

    def save(self, value: Mapping[str, Any]) -> dict[str, Any] | None:
        checked = normalize_review(value)
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                """
                SELECT revision, first_reviewed_at
                FROM human_reviews
                WHERE case_id = ? AND entry_id = ?
                """,
                (checked["case_id"], checked["entry_id"]),
            ).fetchone()
            if checked["verdict"] == "unreviewed":
                connection.execute(
                    "DELETE FROM human_reviews WHERE case_id = ? AND entry_id = ?",
                    (checked["case_id"], checked["entry_id"]),
                )
                connection.commit()
                return None
            now = utc_now()
            revision = int(existing["revision"]) + 1 if existing else 1
            first = existing["first_reviewed_at"] if existing else now
            criteria = checked["criteria"]
            if existing:
                connection.execute(
                    """
                    UPDATE human_reviews
                    SET artifact_sha256 = ?, entry_sha256 = ?, verdict = ?,
                        facts_boundaries = ?, autonomy = ?, bubble_fidelity = ?,
                        personal_acceptance = ?, note = ?, revision = ?,
                        updated_at = ?
                    WHERE case_id = ? AND entry_id = ?
                    """,
                    (
                        checked["artifact_sha256"],
                        checked["entry_sha256"],
                        checked["verdict"],
                        criteria["facts_boundaries"],
                        criteria["autonomy"],
                        criteria["bubble_fidelity"],
                        criteria["personal_acceptance"],
                        checked["note"],
                        revision,
                        now,
                        checked["case_id"],
                        checked["entry_id"],
                    ),
                )
            else:
                connection.execute(
                    """
                    INSERT INTO human_reviews (
                        case_id, entry_id, artifact_sha256, entry_sha256,
                        verdict, facts_boundaries, autonomy, bubble_fidelity,
                        personal_acceptance, note, revision,
                        first_reviewed_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        checked["case_id"],
                        checked["entry_id"],
                        checked["artifact_sha256"],
                        checked["entry_sha256"],
                        checked["verdict"],
                        criteria["facts_boundaries"],
                        criteria["autonomy"],
                        criteria["bubble_fidelity"],
                        criteria["personal_acceptance"],
                        checked["note"],
                        revision,
                        first,
                        now,
                    ),
                )
            row = connection.execute(
                "SELECT * FROM human_reviews WHERE case_id = ? AND entry_id = ?",
                (checked["case_id"], checked["entry_id"]),
            ).fetchone()
            connection.commit()
            assert row is not None
            return self._row_to_record(row)
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def list(self) -> list[dict[str, Any]]:
        connection = self._connect()
        try:
            rows = connection.execute(
                """
                SELECT * FROM human_reviews
                ORDER BY case_id ASC, entry_id ASC
                """
            ).fetchall()
        finally:
            connection.close()
        return [self._row_to_record(row) for row in rows]

    @staticmethod
    def summary(reviews: Iterable[Mapping[str, Any]]) -> dict[str, int]:
        checked = list(reviews)
        counts = {value: 0 for value in ("accepted", "uncertain", "rejected")}
        for item in checked:
            counts[str(item["verdict"])] += 1
        return {
            "reviewed": len(checked),
            **counts,
        }

    def export_document(
        self,
        reviews: Iterable[Mapping[str, Any]] | None = None,
    ) -> dict[str, Any]:
        checked = deepcopy(list(reviews) if reviews is not None else self.list())
        return {
            "schema": EXPORT_SCHEMA,
            "exported_at": utc_now(),
            "scope": "local_human_product_review",
            "does_not_modify_archive": True,
            "not_model_or_independent_quality_evidence": True,
            "contains_free_text_notes": True,
            "summary": self.summary(checked),
            "reviews": checked,
        }


__all__ = [
    "CRITERIA",
    "CRITERION_VALUES",
    "EXPORT_SCHEMA",
    "MAX_NOTE_LENGTH",
    "ReviewError",
    "ReviewStore",
    "SCHEMA",
    "VERDICTS",
    "default_review_database_path",
    "normalize_review",
    "utc_now",
]
