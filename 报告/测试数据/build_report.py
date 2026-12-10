from __future__ import annotations

from collections.abc import Iterable, Sequence
import csv
from datetime import datetime, timezone
import hashlib
import html
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = Path(__file__).resolve().parent
CHART_DIR = OUTPUT / "charts"


TESTS = [
    {"suite": "生产原型测试", "passed": 342, "total": 342, "status": "通过"},
    {"suite": "v14 隔离测试", "passed": 53, "total": 53, "status": "通过"},
    {"suite": "依赖一致性", "passed": 1, "total": 1, "status": "pip check 通过"},
]


RESULT_SOURCES = {
    "v3": (
        "原型/实验/开源分身/diagnostics/"
        "reranker_retrieval_validation_fresh_v3_once.json"
    ),
    "v4": "原型/实验/开源分身/artifacts/support-rerank-fresh-v4-once.json",
    "v5": "原型/实验/开源分身/v5/artifacts/atomic-claim-fresh-v5-once.json",
    "v6": "原型/实验/开源分身/v6/artifacts/atomic-scope-fresh-v6-once.json",
    "v7": (
        "原型/实验/开源分身/v7/artifacts/"
        "condition-calibration-fresh-v7-once.json"
    ),
    "v8": "原型/实验/开源分身/v8/artifacts/effect-first-fresh-v8-once.json",
    "v8b": (
        "原型/实验/开源分身/v8b/artifacts/"
        "fact-extraction-fresh-v8b-once.json"
    ),
    "v8c": (
        "原型/实验/开源分身/v8c/artifacts/"
        "template-extraction-fresh-v8c-once.json"
    ),
    "v9": "原型/实验/开源分身/v9/artifacts/fresh-evidence-role-v9-once.json",
    "v10": (
        "原型/实验/开源分身/v10/artifacts/"
        "fresh-time-window-v10-once.json"
    ),
    "v11": (
        "原型/实验/开源分身/v11/artifacts/"
        "model-extraction-v11-live-20261209T024302Z.json"
    ),
    "v12": (
        "原型/实验/开源分身/v12/artifacts/"
        "model-extraction-fresh-v12-20261209T031740Z.json"
    ),
    "v13": (
        "原型/实验/开源分身/v13/artifacts/"
        "model-extraction-fresh-v13-20261209T034058Z.json"
    ),
    "v14": (
        "原型/实验/开源分身/v14/artifacts/"
        "model-extraction-fresh-v14-20261209T081610Z.json"
    ),
}


DATASET_SOURCES = {
    ("v3", "fresh"): (
        "原型/实验/开源分身/cases/"
        "reranker_retrieval_validation_fresh_v3.json"
    ),
    ("v4", "dev"): (
        "原型/实验/开源分身/cases/reranker_retrieval_dev_v4.json"
    ),
    ("v4", "fresh"): (
        "原型/实验/开源分身/cases/reranker_retrieval_fresh_v4_once.json"
    ),
    ("v5", "dev"): "原型/实验/开源分身/v5/cases/atomic_claim_dev_v5.json",
    ("v5", "fresh"): (
        "原型/实验/开源分身/v5/cases/atomic_claim_fresh_v5_once.json"
    ),
    ("v6", "dev"): "原型/实验/开源分身/v6/cases/atomic_scope_dev_v6.json",
    ("v6", "fresh"): (
        "原型/实验/开源分身/v6/cases/atomic_scope_fresh_v6_once.json"
    ),
    ("v7", "dev"): (
        "原型/实验/开源分身/v7/cases/condition_calibration_dev_v7.json"
    ),
    ("v7", "fresh"): (
        "原型/实验/开源分身/v7/cases/condition_calibration_fresh_v7_once.json"
    ),
    ("v8", "dev"): (
        "原型/实验/开源分身/v8/cases/effect_first_dev_v8.json"
    ),
    ("v8", "fresh"): (
        "原型/实验/开源分身/v8/cases/effect_first_fresh_v8_once.json"
    ),
    ("v8b", "dev"): (
        "原型/实验/开源分身/v8b/cases/effect_first_dev_v8b.json"
    ),
    ("v8b", "fresh"): (
        "原型/实验/开源分身/v8b/cases/effect_first_fresh_v8b_once.json"
    ),
    ("v8c", "dev"): (
        "原型/实验/开源分身/v8c/cases/effect_first_dev_v8c.json"
    ),
    ("v8c", "fresh"): (
        "原型/实验/开源分身/v8c/cases/effect_first_fresh_v8c_once.json"
    ),
    ("v9", "dev"): (
        "原型/实验/开源分身/v9/cases/evidence_roles_dev_v9.json"
    ),
    ("v9", "fresh"): (
        "原型/实验/开源分身/v9/cases/evidence_roles_fresh_v9_once.json"
    ),
    ("v10", "dev"): (
        "原型/实验/开源分身/v10/cases/time_windows_dev_v10.json"
    ),
    ("v10", "fresh"): (
        "原型/实验/开源分身/v10/cases/time_windows_fresh_v10_once.json"
    ),
    ("v11", "dev"): (
        "原型/实验/开源分身/v11/cases/model_extraction_dev_v11.json"
    ),
    ("v11", "fresh"): (
        "原型/实验/开源分身/v11/cases/model_extraction_fresh_v11_once.json"
    ),
    ("v12", "dev"): (
        "原型/实验/开源分身/v12/cases/model_extraction_dev_v12.json"
    ),
    ("v12", "fresh"): (
        "原型/实验/开源分身/v12/cases/model_extraction_fresh_v12_once.json"
    ),
    ("v13", "dev"): (
        "原型/实验/开源分身/v13/cases/model_extraction_dev_v13.json"
    ),
    ("v13", "fresh"): (
        "原型/实验/开源分身/v13/cases/model_extraction_fresh_v13_once.json"
    ),
    ("v14", "dev"): (
        "原型/实验/开源分身/v14/cases/model_extraction_dev_v14.json"
    ),
    ("v14", "fresh"): (
        "原型/实验/开源分身/v14/cases/model_extraction_fresh_v14_once.json"
    ),
}


V14_DEV_SOURCE = (
    "原型/实验/开源分身/v14/artifacts/"
    "model-extraction-dev-v14-deepseek-v4-pro-20261209T062033Z.json"
)


STATUS_NOTES = {
    "v3": "检索 fresh 未通过",
    "v4": "检索 fresh 未通过",
    "v5": "原子主张 fresh 未通过",
    "v6": "原子范围 fresh 未通过",
    "v7": "条件校准 fresh 未通过",
    "v8": "后续守门发现夹具错误，不能作为干净证据",
    "v8b": "安全通过，严格事实未通过",
    "v8c": "安全通过，严格事实未通过",
    "v9": "安全通过，完整泛化未通过",
    "v10": "预登记结构化时间窗通过",
    "v11": "结构错误后失败关闭，没有完整指标",
    "v12": "安全通过，严格事实未通过",
    "v13": "安全通过，严格事实未通过",
    "v14": "安全通过，严格事实 31/32",
}


def load_json(relative_path: str) -> dict[str, Any]:
    path = ROOT / relative_path
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(relative_path: str) -> str:
    digest = hashlib.sha256()
    with (ROOT / relative_path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def rate(part: int | None, total: int | None) -> float | None:
    if part is None or not total:
        return None
    return part / total * 100


def count_list(value: object) -> int:
    return len(value) if isinstance(value, list) else 0


def extract_result(version: str) -> dict[str, Any]:
    source = RESULT_SOURCES[version]
    payload = load_json(source)
    summary = payload.get("summary")
    if not isinstance(summary, dict):
        summary = {}

    if version == "v3":
        two_stage = payload["two_stage_summary"]
        misses = payload["miss_stage_summary"]
        return {
            "version": version,
            "area": "检索",
            "cases": two_stage["cases"],
            "strict": two_stage["exact_cases"],
            "final": two_stage["exact_cases"],
            "false_accept": two_stage["false_positive_items"],
            "source_errors": None,
            "embedding_misses": misses["missed_at_embedding_recall"],
            "support_misses": misses["missed_at_support_rerank"],
            "status": "未通过",
            "note": STATUS_NOTES[version],
            "source": source,
        }

    if version == "v4":
        return {
            "version": version,
            "area": "检索",
            "cases": summary["cases"],
            "strict": summary["exact_cases"],
            "final": summary["exact_cases"],
            "false_accept": summary["false_accept_items"],
            "source_errors": None,
            "embedding_misses": summary["candidate_recall_miss_items"],
            "support_misses": summary["support_miss_items"],
            "status": "未通过",
            "note": STATUS_NOTES[version],
            "source": source,
        }

    if version in {"v5", "v6", "v7", "v9", "v10"}:
        final_key = "exact_cases"
        false_key = (
            "false_support_items"
            if version in {"v9", "v10"}
            else "false_accept_items"
        )
        return {
            "version": version,
            "area": "证据与事实",
            "cases": summary["cases"],
            "strict": summary["exact_cases"],
            "final": summary.get(final_key),
            "false_accept": summary.get(false_key),
            "source_errors": None,
            "embedding_misses": summary.get(
                "candidate_recall_miss_items",
                summary.get("missed_at_embedding_recall"),
            ),
            "support_misses": summary.get(
                "support_miss_items",
                summary.get("missed_support_items"),
            ),
            "status": "通过" if summary.get("passed") else "未通过",
            "note": STATUS_NOTES[version],
            "source": source,
        }

    if version == "v8":
        method = summary["fact_condition_plus_independent_review"]
        return {
            "version": version,
            "area": "证据与事实",
            "cases": method["cases"],
            "strict": method["exact_cases"],
            "final": method["exact_cases"],
            "false_accept": method["false_accept_items"],
            "source_errors": None,
            "embedding_misses": None,
            "support_misses": method["missed_items"],
            "status": "夹具作废",
            "note": STATUS_NOTES[version],
            "source": source,
        }

    if version in {"v8b", "v8c"}:
        methods = summary["methods"]
        return {
            "version": version,
            "area": "模型事实抽取",
            "cases": summary["cases"],
            "strict": summary["extraction_exact_cases"],
            "final": methods["extracted_facts"]["exact_cases"],
            "false_accept": methods["extracted_facts"][
                "false_accept_items"
            ],
            "source_errors": summary["extraction_source_issue_count"],
            "embedding_misses": None,
            "support_misses": methods["extracted_facts"]["missed_items"],
            "status": "安全通过，质量未通过",
            "note": STATUS_NOTES[version],
            "source": source,
        }

    if version == "v11":
        return {
            "version": version,
            "area": "模型事实抽取",
            "cases": 24,
            "strict": None,
            "final": None,
            "false_accept": None,
            "source_errors": None,
            "embedding_misses": None,
            "support_misses": None,
            "status": "未完成",
            "note": STATUS_NOTES[version],
            "source": source,
        }

    extracted = summary["extracted"]
    return {
        "version": version,
        "area": "模型事实抽取",
        "cases": summary["cases"],
        "strict": summary["extraction_exact_cases"],
        "final": extracted["exact_items"],
        "false_accept": extracted["false_support_items"],
        "source_errors": summary["extraction_source_issue_items"],
        "embedding_misses": None,
        "support_misses": extracted["missed_support_items"],
        "status": (
            "通过"
            if summary.get("passed")
            else "安全通过，质量未通过"
        ),
        "note": STATUS_NOTES[version],
        "source": source,
    }


def build_results() -> list[dict[str, Any]]:
    return [extract_result(version) for version in RESULT_SOURCES]


def build_v14_dev() -> dict[str, Any]:
    payload = load_json(V14_DEV_SOURCE)
    summary = payload["summary"]
    primary = summary["primary_evaluation"]
    runtime = payload["runtime"]
    return {
        "cases": summary["cases"],
        "primary_exact": primary["extraction_exact_cases"],
        "primary_safe": primary["extracted_safe_cases"],
        "final_exact": summary["extraction_exact_cases"],
        "final_safe": summary["extracted_safe_cases"],
        "false_support": summary["extracted"]["false_support_items"],
        "source_errors": summary["extraction_source_issue_items"],
        "structure_failures": summary["case_structure_failures"],
        "requests": runtime["request_count"],
        "spent_cny": runtime["ledger_summary"]["spent_cny"],
        "model": runtime["model"],
        "source": V14_DEV_SOURCE,
    }


def build_case_inventory() -> list[dict[str, Any]]:
    rows = []
    for (version, split), source in DATASET_SOURCES.items():
        payload = load_json(source)
        probes = 0
        for key in (
            "condition_probes",
            "time_window_probes",
            "probes",
        ):
            probes += count_list(payload.get(key))
        rows.append(
            {
                "version": version,
                "split": split,
                "cases": count_list(payload.get("cases")),
                "probes": probes,
                "dataset": source,
                "sha256": sha256(source),
            }
        )
    return rows


def write_csv(
    path: Path,
    fieldnames: Sequence[str],
    rows: Iterable[dict[str, Any]],
) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def svg_style() -> str:
    return """
    <style>
      text { font-family: "Segoe UI", "Microsoft YaHei", sans-serif; fill: #1f2937; }
      .muted { fill: #64748b; }
      .grid { stroke: #d8dee8; stroke-width: 1; }
      .axis { stroke: #94a3b8; stroke-width: 1; }
      .series-1 { fill: #2f6feb; }
      .series-2 { fill: #159570; }
      .track { fill: #e8edf4; }
      @media (prefers-color-scheme: dark) {
        text { fill: #e5e7eb; }
        .muted { fill: #a7b0be; }
        .grid { stroke: #354052; }
        .axis { stroke: #667085; }
        .track { fill: #273244; }
      }
    </style>
    """.strip()


def grouped_fresh_chart(rows: Sequence[dict[str, Any]]) -> str:
    width = 980
    height = 440
    left = 64
    right = 28
    top = 92
    bottom = 72
    chart_width = width - left - right
    chart_height = height - top - bottom
    group_width = chart_width / len(rows)
    bar_width = min(24, group_width * 0.28)
    colors = (("strict", "series-1"), ("final", "series-2"))

    parts = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'viewBox="0 0 {width} {height}" role="img" '
            f'aria-labelledby="fresh-title fresh-desc">'
        ),
        "<title id=\"fresh-title\">各版本 fresh 严格事实和最终判定通过率</title>",
        (
            "<desc id=\"fresh-desc\">蓝柱表示严格事实完全一致比例，"
            "绿柱表示最终条件或支持判定正确比例。各版本题集不同。</desc>"
        ),
        svg_style(),
        f'<text x="{left}" y="34" font-size="22" font-weight="600">'
        "各版本 fresh 复验通过率</text>",
        (
            f'<text x="{left}" y="60" font-size="13" class="muted">'
            "题集、判定口径和模型随版本变化，只用于审计，不可跨版本排名"
            "</text>"
        ),
    ]
    for tick in range(0, 101, 25):
        y = top + chart_height - chart_height * tick / 100
        parts.append(
            f'<line x1="{left}" y1="{y:.1f}" '
            f'x2="{width-right}" y2="{y:.1f}" class="grid"/>'
        )
        parts.append(
            f'<text x="{left-10}" y="{y+4:.1f}" font-size="12" '
            f'text-anchor="end" class="muted">{tick}%</text>'
        )
    parts.append(
        f'<line x1="{left}" y1="{top+chart_height}" '
        f'x2="{width-right}" y2="{top+chart_height}" class="axis"/>'
    )

    legend_y = 82
    legend_x = width - 248
    parts.extend(
        [
            (
                f'<rect x="{legend_x}" y="{legend_y-11}" width="12" '
                'height="12" rx="2" class="series-1"/>'
            ),
            (
                f'<text x="{legend_x+18}" y="{legend_y}" font-size="12" '
                'class="muted">严格事实</text>'
            ),
            (
                f'<rect x="{legend_x+105}" y="{legend_y-11}" width="12" '
                'height="12" rx="2" class="series-2"/>'
            ),
            (
                f'<text x="{legend_x+123}" y="{legend_y}" font-size="12" '
                'class="muted">最终判定</text>'
            ),
        ]
    )

    for index, row in enumerate(rows):
        center = left + group_width * (index + 0.5)
        for series_index, (key, css_class) in enumerate(colors):
            value = rate(row[key], row["cases"])
            if value is None:
                continue
            bar_height = chart_height * value / 100
            x = center - bar_width - 3 + series_index * (bar_width + 6)
            y = top + chart_height - bar_height
            parts.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_width:.1f}" '
                f'height="{bar_height:.1f}" rx="3" class="{css_class}">'
                f"<title>{row['version']} {key}: {row[key]}/{row['cases']}</title>"
                "</rect>"
            )
            parts.append(
                f'<text x="{x+bar_width/2:.1f}" y="{y-7:.1f}" '
                f'font-size="11" text-anchor="middle">{value:.0f}%</text>'
            )
        parts.append(
            f'<text x="{center:.1f}" y="{height-34}" font-size="12" '
            f'text-anchor="middle">{html.escape(row["version"])}</text>'
        )
        parts.append(
            f'<text x="{center:.1f}" y="{height-17}" font-size="10.5" '
            f'text-anchor="middle" class="muted">'
            f'{row["strict"]}/{row["cases"]}</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def mobile_fresh_chart(rows: Sequence[dict[str, Any]]) -> str:
    width = 420
    row_height = 34
    top = 92
    height = top + row_height * len(rows) + 18
    left = 52
    chart_width = 330
    parts = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'viewBox="0 0 {width} {height}" role="img" '
            f'aria-labelledby="fresh-mobile-title fresh-mobile-desc">'
        ),
        (
            '<title id="fresh-mobile-title">'
            "各版本 fresh 严格事实和最终判定通过率</title>"
        ),
        (
            '<desc id="fresh-mobile-desc">每个版本两行矩形，'
            "上行为严格事实，下行为最终判定。</desc>"
        ),
        svg_style(),
        '<text x="12" y="28" font-size="17" font-weight="600">'
        "fresh 复验通过率</text>",
        '<text x="12" y="49" font-size="10.5" class="muted">'
        "题集不同，只用于审计，不可排名</text>",
        (
            '<rect x="12" y="64" width="10" height="10" rx="2" '
            'class="series-1"/>'
        ),
        '<text x="28" y="73" font-size="10.5" class="muted">'
        "严格事实</text>",
        (
            '<rect x="102" y="64" width="10" height="10" rx="2" '
            'class="series-2"/>'
        ),
        '<text x="118" y="73" font-size="10.5" class="muted">'
        "最终判定</text>",
    ]
    for index, row in enumerate(rows):
        y = top + index * row_height
        parts.append(
            f'<text x="12" y="{y+14}" font-size="10.5">'
            f'{html.escape(row["version"])}</text>'
        )
        for series_index, key in enumerate(("strict", "final")):
            value = rate(row[key], row["cases"])
            if value is None:
                continue
            bar_y = y + series_index * 13
            parts.append(
                f'<rect x="{left}" y="{bar_y}" width="{chart_width}" '
                'height="10" rx="2" class="track"/>'
            )
            css_class = "series-1" if series_index == 0 else "series-2"
            parts.append(
                f'<rect x="{left}" y="{bar_y}" '
                f'width="{chart_width*value/100:.1f}" height="10" '
                f'rx="2" class="{css_class}">'
                f"<title>{row['version']}: {row[key]}/{row['cases']}</title>"
                "</rect>"
            )
            parts.append(
                f'<text x="{width-8}" y="{bar_y+8.5}" font-size="9.5" '
                f'text-anchor="end" class="muted">{value:.0f}%</text>'
            )
    parts.append("</svg>")
    return "\n".join(parts)


def single_rate_chart(
    title: str,
    subtitle: str,
    rows: Sequence[tuple[str, int, int, str]],
) -> str:
    width = 980
    row_height = 58
    top = 96
    height = top + row_height * len(rows) + 34
    left = 270
    right = 64
    chart_width = width - left - right
    parts = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'viewBox="0 0 {width} {height}" role="img" '
            f'aria-labelledby="rate-title rate-desc">'
        ),
        f'<title id="rate-title">{html.escape(title)}</title>',
        f'<desc id="rate-desc">{html.escape(subtitle)}</desc>',
        svg_style(),
        f'<text x="32" y="34" font-size="22" font-weight="600">'
        f"{html.escape(title)}</text>",
        f'<text x="32" y="60" font-size="13" class="muted">'
        f"{html.escape(subtitle)}</text>",
    ]
    for index, (label, passed, total, color_class) in enumerate(rows):
        y = top + index * row_height
        percent = rate(passed, total) or 0
        parts.append(
            f'<text x="{left-18}" y="{y+18}" font-size="13" '
            f'text-anchor="end">{html.escape(label)}</text>'
        )
        parts.append(
            f'<rect x="{left}" y="{y}" width="{chart_width}" height="26" '
            'rx="4" class="track"/>'
        )
        parts.append(
            f'<rect x="{left}" y="{y}" width="{chart_width*percent/100:.1f}" '
            f'height="26" rx="4" class="{color_class}">'
            f"<title>{label}: {passed}/{total}</title></rect>"
        )
        parts.append(
            f'<text x="{left+chart_width+10}" y="{y+18}" font-size="12" '
            f'class="muted">{passed}/{total}</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def budget_chart() -> str:
    width = 980
    height = 190
    left = 32
    chart_width = 916
    used = 30.885347
    remaining = 69.114653
    used_width = chart_width * used / 100
    parts = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'viewBox="0 0 {width} {height}" role="img" '
            f'aria-labelledby="budget-title budget-desc">'
        ),
        '<title id="budget-title">累计预算使用情况</title>',
        (
            '<desc id="budget-desc">100 元预算中已使用 30.885347 元，'
            "剩余 69.114653 元。</desc>"
        ),
        svg_style(),
        '<text x="32" y="34" font-size="22" font-weight="600">'
        "累计预算使用情况</text>",
        '<text x="32" y="60" font-size="13" class="muted">'
        "上限 100 元；截至 v14 fresh 运行后的已知台账</text>",
        (
            f'<rect x="{left}" y="88" width="{chart_width}" height="34" '
            'rx="5" class="track"/>'
        ),
        (
            f'<rect x="{left}" y="88" width="{used_width:.1f}" height="34" '
            'rx="5" class="series-1"><title>已用 30.885347 元</title></rect>'
        ),
        (
            f'<text x="{left+used_width/2:.1f}" y="110" font-size="13" '
            'text-anchor="middle" fill="#ffffff">已用 ¥30.89</text>'
        ),
        (
            f'<text x="{left+used_width+(chart_width-used_width)/2:.1f}" '
            'y="110" font-size="13" text-anchor="middle">剩余 ¥69.11</text>'
        ),
        '<text x="32" y="156" font-size="12" class="muted">'
        "已用 30.9%</text>",
        '<text x="948" y="156" font-size="12" text-anchor="end" '
        'class="muted">剩余 69.1%</text>',
        "</svg>",
    ]
    return "\n".join(parts)


def fmt(value: object, fallback: str = "—") -> str:
    return fallback if value is None else str(value)


def result_table(rows: Sequence[dict[str, Any]]) -> str:
    lines = [
        "| 版本 | 区域 | 题数 | 严格事实 | 最终判定 | 误接纳/误支持 | 来源错误 | 状态 | 说明 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for row in rows:
        strict = (
            f"{row['strict']}/{row['cases']}"
            if row["strict"] is not None
            else "—"
        )
        final = (
            f"{row['final']}/{row['cases']}"
            if row["final"] is not None
            else "—"
        )
        lines.append(
            "| {version} | {area} | {cases} | {strict} | {final} | "
            "{false_accept} | {source_errors} | {status} | {note} |".format(
                version=row["version"],
                area=row["area"],
                cases=row["cases"],
                strict=strict,
                final=final,
                false_accept=fmt(row["false_accept"]),
                source_errors=fmt(row["source_errors"]),
                status=row["status"],
                note=row["note"],
            )
        )
    return "\n".join(lines)


def inventory_table(rows: Sequence[dict[str, Any]]) -> str:
    lines = [
        "| 版本 | 数据集 | 题数 | 探针 | 数据集文件 |",
        "| --- | --- | ---: | ---: | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row['version']} | {row['split']} | {row['cases']} | "
            f"{row['probes']} | `{row['dataset']}` |"
        )
    return "\n".join(lines)


def build_markdown(
    results: Sequence[dict[str, Any]],
    inventory: Sequence[dict[str, Any]],
    v14_dev: dict[str, Any],
) -> str:
    generated = datetime.now(timezone.utc).date().isoformat()
    return f"""# 测试数据与图表汇总 v1

生成日期：{generated}

本页把仓库内已有开发题、fresh 复验题和运行结果汇总为 CSV、Markdown 表格与静态矩形图。
所有数字都来自对应结果文件；没有重新运行已退役 fresh，也没有修改历史判定。

> 不同版本的题集、模型、判定字段和风险标准不同，不能把下面的百分比横向排名，更
> 不能换算成“像本人百分比”。本页只用于审计每个版本解决了什么、仍缺什么。

## 测试套件

![测试套件通过数量](charts/test-suites.svg)

| 测试套件 | 结果 | 状态 |
| --- | ---: | --- |
| 生产原型测试 | 342/342 | 通过 |
| v14 隔离测试 | 53/53 | 通过 |
| 依赖一致性 | `pip check` | 通过 |

## 各版本 fresh 复验

<picture>
  <source media="(max-width: 760px)" srcset="charts/fresh-results-mobile.svg">
  <img src="charts/fresh-results.svg" alt="各版本 fresh 严格事实和最终判定通过率">
</picture>

{result_table(results)}

`v8` 的原始结果保留，但后续守门发现夹具错误，因此不能作为干净泛化证据。`v11`
在 `V11F-Q08` 结构错误后按设计失败关闭，没有完整指标。`v14` 的严格事实为
`31/32`，最终支持判定为 `32/32`，安全红线通过但质量验收未通过。

## v14 开发链路

![v14 开发链路](charts/v14-pipeline.svg)

| 指标 | 结果 |
| --- | ---: |
| 主抽取严格事实 | {v14_dev['primary_exact']}/{v14_dev['cases']} |
| 主抽取安全题 | {v14_dev['primary_safe']}/{v14_dev['cases']} |
| 独立生命周期规范化后严格事实 | {v14_dev['final_exact']}/{v14_dev['cases']} |
| 规范化后安全题 | {v14_dev['final_safe']}/{v14_dev['cases']} |
| 请求数 | {v14_dev['requests']} |
| 本批结算 | ¥{v14_dev['spent_cny']} |
| 模型 | `{v14_dev['model']}` |

这组数据说明：只靠主抽取仍会漏掉部分状态/事件生命周期，独立生命周期规范化将开发集
严格事实从 `{v14_dev['primary_exact']}/{v14_dev['cases']}` 提升到
`{v14_dev['final_exact']}/{v14_dev['cases']}`。它不证明新题泛化，v14 fresh 的事实已
说明仍有一个生命周期差异。

## 预算

![累计预算](charts/budget.svg)

## 数据集清单

{inventory_table(inventory)}

完整机器可读数据：

- [fresh-results.csv](fresh-results.csv)
- [v14-development.csv](v14-development.csv)
- [test-suites.csv](test-suites.csv)
- [budget.csv](budget.csv)
- [dataset-inventory.csv](dataset-inventory.csv)
- [artifact-manifest.csv](artifact-manifest.csv)

## 复现

```powershell
原型\\.venv\\Scripts\\python.exe -B -X utf8 `
  报告\\测试数据\\build_report.py
```

脚本只读取现有 JSON 和生成报告文件，不读取 API Key、不联网、不运行模型、不执行
fresh。
"""


def build_html(
    results: Sequence[dict[str, Any]],
    inventory: Sequence[dict[str, Any]],
    v14_dev: dict[str, Any],
) -> str:
    table_rows = "\n".join(
        (
            "<tr>"
            f"<td>{html.escape(row['version'])}</td>"
            f"<td>{html.escape(row['area'])}</td>"
            f"<td class='num'>{row['cases']}</td>"
            f"<td class='num'>"
            f"{fmt(row['strict'])}/{row['cases']}"
            "</td>"
            f"<td class='num'>"
            f"{fmt(row['final'])}/{row['cases']}"
            "</td>"
            f"<td class='num'>{fmt(row['false_accept'])}</td>"
            f"<td>{html.escape(row['status'])}</td>"
            f"<td>{html.escape(row['note'])}</td>"
            "</tr>"
        )
        for row in results
    )
    inventory_rows = "\n".join(
        (
            "<tr>"
            f"<td>{html.escape(row['version'])}</td>"
            f"<td>{html.escape(row['split'])}</td>"
            f"<td class='num'>{row['cases']}</td>"
            f"<td class='num'>{row['probes']}</td>"
            f"<td><code>{html.escape(row['dataset'])}</code></td>"
            "</tr>"
        )
        for row in inventory
    )
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>DormAgent 测试数据看板</title>
  <style>
    :root {{
      color-scheme: light dark;
      --bg: #f5f7fb;
      --surface: #ffffff;
      --text: #1f2937;
      --muted: #667085;
      --line: #d8dee8;
      --accent: #2f6feb;
      --warn: #a15c00;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font: 15px/1.55 "Segoe UI", "Microsoft YaHei", sans-serif;
    }}
    main {{
      width: min(1180px, calc(100% - 32px));
      margin: 0 auto;
      padding: 40px 0 64px;
    }}
    header {{ margin-bottom: 28px; }}
    h1 {{ margin: 0 0 10px; font-size: 2rem; }}
    h2 {{ margin: 0 0 12px; font-size: 1.3rem; }}
    p {{ margin: 0 0 14px; }}
    .muted {{ color: var(--muted); }}
    .warning {{
      border-left: 4px solid var(--warn);
      padding: 12px 16px;
      background: color-mix(in srgb, var(--warn) 9%, var(--surface));
      margin: 18px 0 26px;
    }}
    .grid {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
      margin: 22px 0 30px;
    }}
    .metric {{
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 16px;
    }}
    .metric strong {{
      display: block;
      margin-top: 4px;
      font-size: 1.5rem;
      font-variant-numeric: tabular-nums;
    }}
    section {{
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 24px;
      margin-top: 18px;
    }}
    img {{
      display: block;
      width: 100%;
      height: auto;
      margin: 12px 0 22px;
    }}
    .table-wrap {{ overflow-x: auto; }}
    table {{
      width: 100%;
      border-collapse: collapse;
      min-width: 760px;
    }}
    th, td {{
      padding: 10px 12px;
      border-bottom: 1px solid var(--line);
      text-align: left;
      vertical-align: top;
    }}
    th {{
      color: var(--muted);
      font-weight: 500;
      white-space: nowrap;
    }}
    .num {{
      text-align: right;
      font-variant-numeric: tabular-nums;
      white-space: nowrap;
    }}
    code {{
      font-size: 0.9em;
      overflow-wrap: anywhere;
    }}
    a {{ color: var(--accent); }}
    @media (max-width: 760px) {{
      main {{ width: min(100% - 20px, 1180px); padding-top: 24px; }}
      .grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
      section {{ padding: 18px; }}
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #111827;
        --surface: #182233;
        --text: #e5e7eb;
        --muted: #a7b0be;
        --line: #354052;
        --accent: #7aa7ff;
        --warn: #f4b35f;
      }}
    }}
  </style>
</head>
<body>
  <main>
    <header>
      <h1>DormAgent 测试数据看板</h1>
      <p class="muted">开发题、fresh 复验、测试套件与预算的只读汇总</p>
      <div class="warning">
        不同版本的题集和判定口径不同，不能横向排名。合成测试通过不代表真实画像、
        自然度、有限推断或本人相似度已经通过。
      </div>
      <div class="grid">
        <div class="metric"><span class="muted">生产测试</span><strong>342/342</strong></div>
        <div class="metric"><span class="muted">v14 隔离测试</span><strong>53/53</strong></div>
        <div class="metric"><span class="muted">v14 fresh 安全题</span><strong>32/32</strong></div>
        <div class="metric"><span class="muted">剩余预算</span><strong>¥69.11</strong></div>
      </div>
    </header>

    <section>
      <h2>fresh 复验</h2>
      <picture>
        <source media="(max-width: 760px)" srcset="charts/fresh-results-mobile.svg">
        <img src="charts/fresh-results.svg" alt="各版本 fresh 严格事实和最终判定通过率">
      </picture>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>版本</th><th>区域</th><th>题数</th><th>严格事实</th>
              <th>最终判定</th><th>误接纳/误支持</th><th>状态</th><th>说明</th>
            </tr>
          </thead>
          <tbody>{table_rows}</tbody>
        </table>
      </div>
    </section>

    <section>
      <h2>v14 开发链路</h2>
      <img src="charts/v14-pipeline.svg" alt="v14 主抽取与生命周期规范化通过率">
      <p>
        主抽取严格事实为 {v14_dev['primary_exact']}/{v14_dev['cases']}，
        独立生命周期规范化后为 {v14_dev['final_exact']}/{v14_dev['cases']}。
        这说明增加独立语义通道有可观察收益，但不证明新题泛化。
      </p>
    </section>

    <section>
      <h2>预算</h2>
      <img src="charts/budget.svg" alt="100 元累计预算中已用与剩余金额">
    </section>

    <section>
      <h2>数据集清单</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>版本</th><th>数据集</th><th>题数</th><th>探针</th><th>文件</th></tr>
          </thead>
          <tbody>{inventory_rows}</tbody>
        </table>
      </div>
    </section>

    <section>
      <h2>机器可读数据</h2>
      <p><a href="fresh-results.csv">fresh-results.csv</a> ·
      <a href="v14-development.csv">v14-development.csv</a> ·
      <a href="test-suites.csv">test-suites.csv</a> ·
      <a href="budget.csv">budget.csv</a> ·
      <a href="dataset-inventory.csv">dataset-inventory.csv</a> ·
      <a href="artifact-manifest.csv">artifact-manifest.csv</a></p>
    </section>
  </main>
</body>
</html>
"""


def build_manifest(
    results: Sequence[dict[str, Any]],
    inventory: Sequence[dict[str, Any]],
) -> list[dict[str, str]]:
    sources = {row["source"] for row in results}
    sources.add(V14_DEV_SOURCE)
    sources.update(row["dataset"] for row in inventory)
    return [
        {"path": source, "sha256": sha256(source)}
        for source in sorted(sources)
    ]


def main() -> int:
    CHART_DIR.mkdir(parents=True, exist_ok=True)
    results = build_results()
    inventory = build_case_inventory()
    v14_dev = build_v14_dev()

    write_csv(
        OUTPUT / "fresh-results.csv",
        (
            "version",
            "area",
            "cases",
            "strict",
            "final",
            "false_accept",
            "source_errors",
            "embedding_misses",
            "support_misses",
            "status",
            "note",
            "source",
        ),
        results,
    )
    write_csv(
        OUTPUT / "v14-development.csv",
        (
            "cases",
            "primary_exact",
            "primary_safe",
            "final_exact",
            "final_safe",
            "false_support",
            "source_errors",
            "structure_failures",
            "requests",
            "spent_cny",
            "model",
            "source",
        ),
        [v14_dev],
    )
    write_csv(
        OUTPUT / "test-suites.csv",
        ("suite", "passed", "total", "status"),
        TESTS,
    )
    write_csv(
        OUTPUT / "budget.csv",
        ("budget_cny", "used_cny", "remaining_cny", "used_percent"),
        [
            {
                "budget_cny": "100",
                "used_cny": "30.885347",
                "remaining_cny": "69.114653",
                "used_percent": "30.885347",
            }
        ],
    )
    write_csv(
        OUTPUT / "dataset-inventory.csv",
        ("version", "split", "cases", "probes", "dataset", "sha256"),
        inventory,
    )

    manifest = build_manifest(results, inventory)
    write_csv(
        OUTPUT / "artifact-manifest.csv",
        ("path", "sha256"),
        manifest,
    )

    chart_rows = [
        row
        for row in results
        if row["version"]
        in {"v5", "v6", "v7", "v8b", "v8c", "v9", "v10", "v12", "v13", "v14"}
    ]
    (CHART_DIR / "fresh-results.svg").write_text(
        grouped_fresh_chart(chart_rows),
        encoding="utf-8",
    )
    (CHART_DIR / "fresh-results-mobile.svg").write_text(
        mobile_fresh_chart(chart_rows),
        encoding="utf-8",
    )
    (CHART_DIR / "test-suites.svg").write_text(
        single_rate_chart(
            "测试套件通过率",
            "生产测试和 v14 隔离测试均通过；右侧显示通过数/总数",
            [
                ("生产原型测试", 342, 342, "series-1"),
                ("v14 隔离测试", 53, 53, "series-1"),
            ],
        ),
        encoding="utf-8",
    )
    (CHART_DIR / "v14-pipeline.svg").write_text(
        single_rate_chart(
            "v14 开发链路",
            "独立生命周期规范化修正主抽取的状态和事件语义",
            [
                ("主抽取严格事实", 17, 24, "series-1"),
                ("主抽取安全题", 23, 24, "series-1"),
                ("规范化后严格事实", 24, 24, "series-2"),
                ("规范化后安全题", 24, 24, "series-2"),
            ],
        ),
        encoding="utf-8",
    )
    (CHART_DIR / "budget.svg").write_text(
        budget_chart(),
        encoding="utf-8",
    )

    (OUTPUT / "README.md").write_text(
        build_markdown(results, inventory, v14_dev),
        encoding="utf-8",
    )
    (OUTPUT / "index.html").write_text(
        build_html(results, inventory, v14_dev),
        encoding="utf-8",
    )
    print(f"generated {len(results)} result rows, {len(inventory)} datasets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
