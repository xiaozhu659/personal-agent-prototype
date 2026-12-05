"""Scene/dimension counters that keep unreviewed and failed work visible."""

from __future__ import annotations

from collections import Counter, defaultdict


OUTCOME_LABELS = ("模型通过", "调用后回退", "本机规则接管", "未运行")


def grouped_report(records: list[dict]) -> dict:
    """Count outcomes and ratings by scene and dimension; never compute a total score."""
    grouped: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for record in records:
        scene = record.get("scene") if isinstance(record.get("scene"), str) else "未分类"
        dimension = record.get("dimension") if isinstance(record.get("dimension"), str) else "未评"
        counts = grouped[(scene or "未分类", dimension or "未评")]
        outcome = record.get("outcome")
        status = outcome.get("status") if isinstance(outcome, dict) else None
        if status in OUTCOME_LABELS:
            counts[status] += 1
        rating = record.get("rating")
        if rating is None or rating == "":
            counts["尚未评分"] += 1
        else:
            counts[f"评分:{rating}"] += 1
        if record.get("generation_failed") is True:
            counts["生成失败"] += 1
        reason = outcome.get("reason", "") if isinstance(outcome, dict) else ""
        if status == "调用后回退" and isinstance(reason, str) and reason.startswith("REDLINE:"):
            counts["红线回退"] += 1

    return {
        f"{scene}｜{dimension}": {key: counts[key] for key in sorted(counts)}
        for (scene, dimension), counts in sorted(grouped.items())
    }
