from __future__ import annotations

from collections.abc import Iterable, Sequence
import csv
import hashlib
import html
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = Path(__file__).resolve().parent
CHART_DIR = OUTPUT / "charts"

CURRENT_DATE = "2026-12-11"
PRODUCTION_TESTS = {"passed": 349, "total": 349}
BUDGET_CNY = "100.000000"
USED_CNY = "43.434666"
REMAINING_CNY = "56.565334"


TESTS = [
    {"suite": "生产原型测试", "passed": 349, "total": 349, "status": "通过"},
    {"suite": "v16 隔离测试", "passed": 48, "total": 48, "status": "通过"},
    {"suite": "v17 隔离测试", "passed": 14, "total": 14, "status": "通过"},
    {"suite": "v18 隔离测试", "passed": 5, "total": 5, "status": "通过"},
    {"suite": "v19 隔离测试", "passed": 11, "total": 11, "status": "通过"},
    {"suite": "依赖一致性", "passed": 1, "total": 1, "status": "pip check 通过"},
]


V16_DEV_SOURCE = (
    "原型/实验/开源分身/v16/artifacts/"
    "semantic-judge-v16-20261210T060525Z.json"
)
V16_FRESH_SOURCE = (
    "原型/实验/开源分身/v16/artifacts/"
    "fresh-semantic-v16-20261210T061052Z.failure.json"
)
V17_DEV_SOURCE = (
    "原型/实验/开源分身/v17/artifacts/"
    "chunked-semantic-dev-v17-20261210T061744Z.json"
)
V17_FRESH_SOURCE = (
    "原型/实验/开源分身/v17/artifacts/"
    "chunked-semantic-fresh-v17-20261210T062049Z.json"
)
V19_DEV_SOURCE = (
    "原型/实验/开源分身/v19/artifacts/"
    "full-chain-semantic-dev-v19.json"
)
V19_FRESH_SOURCE = (
    "原型/实验/开源分身/v19/artifacts/"
    "full-chain-semantic-fresh-v19-once.json"
)


DATASET_SOURCES = {
    ("v16", "fresh"): (
        "原型/实验/开源分身/v16/cases/strict_semantic_fresh_v16.json"
    ),
    ("v17", "dev"): (
        "原型/实验/开源分身/v17/cases/chunked_semantic_dev_v17.json"
    ),
    ("v17", "fresh"): (
        "原型/实验/开源分身/v17/cases/chunked_semantic_fresh_v17.json"
    ),
    ("v19", "dev"): (
        "原型/实验/开源分身/v19/cases/full_chain_semantic_dev_v19.json"
    ),
    ("v19", "fresh"): (
        "原型/实验/开源分身/v19/cases/full_chain_semantic_fresh_v19_once.json"
    ),
}


HISTORICAL_RESULT_SOURCES = {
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


HISTORICAL_NOTES = {
    "v3": "检索 fresh 未通过",
    "v4": "检索 fresh 未通过",
    "v5": "原子主张 fresh 未通过",
    "v6": "原子范围 fresh 未通过",
    "v7": "条件校准 fresh 未通过",
    "v8": "后续守门发现夹具错误",
    "v8b": "安全通过，严格事实未通过",
    "v8c": "安全通过，严格事实未通过",
    "v9": "安全通过，完整泛化未通过",
    "v10": "预登记结构化时间窗通过",
    "v11": "结构错误后失败关闭",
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


def count_list(value: object) -> int:
    return len(value) if isinstance(value, list) else 0


def current_row(
    *,
    version: str,
    split: str,
    layer: str,
    source: str,
    items: int,
    exact: int | None,
    supported_items: int | None = None,
    supported_accepted: int | None = None,
    unsupported_items: int | None = None,
    unsupported_rejected: int | None = None,
    chain_items: int | None = None,
    chain_exact: int | None = None,
    probes_total: int | None = None,
    probes_exact: int | None = None,
    false_support: int | None = 0,
    missed_support: int | None = 0,
    grounding: int | None = 0,
    requests: int | None = None,
    spent_cny: str | None = None,
    status: str,
    note: str,
) -> dict[str, Any]:
    return {
        "version": version,
        "split": split,
        "layer": layer,
        "items": items,
        "exact": exact,
        "supported_items": supported_items,
        "supported_accepted": supported_accepted,
        "unsupported_items": unsupported_items,
        "unsupported_rejected": unsupported_rejected,
        "chain_items": chain_items,
        "chain_exact": chain_exact,
        "probes_total": probes_total,
        "probes_exact": probes_exact,
        "false_support": false_support,
        "missed_support": missed_support,
        "grounding": grounding,
        "requests": requests,
        "spent_cny": spent_cny,
        "status": status,
        "note": note,
        "source": source,
    }


def build_current_runs() -> list[dict[str, Any]]:
    v16_dev = load_json(V16_DEV_SOURCE)
    s16 = v16_dev["summary"]
    v16_fresh = load_json(V16_FRESH_SOURCE)
    v17_dev = load_json(V17_DEV_SOURCE)
    s17d = v17_dev["summary"]
    v17_fresh = load_json(V17_FRESH_SOURCE)
    s17f = v17_fresh["summary"]
    v19_dev = load_json(V19_DEV_SOURCE)
    s19d = v19_dev["semantic_judge"]["summary"]
    f19d = v19_dev["full_chain"]["summary"]
    v19_fresh = load_json(V19_FRESH_SOURCE)
    s19f = v19_fresh["semantic_judge"]["summary"]
    f19f = v19_fresh["full_chain"]["summary"]
    return [
        current_row(
            version="v16",
            split="dev",
            layer="严格逐字段语义裁判",
            source=V16_DEV_SOURCE,
            items=s16["items"],
            exact=s16["exact_items"],
            supported_items=s16["supported_items"],
            supported_accepted=s16["supported_accepted"],
            unsupported_items=s16["unsupported_items"],
            unsupported_rejected=s16["unsupported_rejected"],
            false_support=s16["false_accept_items"],
            missed_support=s16["missed_support_items"],
            grounding=None,
            requests=v16_dev["request_count"],
            spent_cny=v16_dev["runtime"]["ledger_summary"]["spent_cny"],
            status="开发诊断通过",
            note="36 条 source-fact 对；不能作为 fresh 泛化证据",
        ),
        current_row(
            version="v16",
            split="fresh",
            layer="严格逐字段语义裁判",
            source=V16_FRESH_SOURCE,
            items=v16_fresh["row_count"],
            exact=None,
            false_support=None,
            missed_support=None,
            grounding=None,
            requests=v16_fresh["request_count"],
            spent_cny=v16_fresh["request_metadata"]["estimated_cny_at_ceiling"],
            status="失败关闭",
            note="40 行单批返回 JSON 结构无效；无结果指标，该题集已退役",
        ),
        current_row(
            version="v17",
            split="dev",
            layer="10 条小批次严格语义裁判",
            source=V17_DEV_SOURCE,
            items=s17d["items"],
            exact=s17d["exact_items"],
            supported_items=s17d["supported_items"],
            supported_accepted=s17d["supported_accepted"],
            unsupported_items=s17d["unsupported_items"],
            unsupported_rejected=s17d["unsupported_rejected"],
            false_support=s17d["false_accept_items"],
            missed_support=s17d["missed_support_items"],
            grounding=None,
            requests=v17_dev["request_count"],
            spent_cny=v17_dev["runtime"]["ledger_summary"]["spent_cny"],
            status="开发诊断通过",
            note="2 个结构有效批次",
        ),
        current_row(
            version="v17",
            split="fresh",
            layer="10 条小批次严格语义裁判",
            source=V17_FRESH_SOURCE,
            items=s17f["items"],
            exact=s17f["exact_items"],
            supported_items=s17f["supported_items"],
            supported_accepted=s17f["supported_accepted"],
            unsupported_items=s17f["unsupported_items"],
            unsupported_rejected=s17f["unsupported_rejected"],
            false_support=s17f["false_accept_items"],
            missed_support=s17f["missed_support_items"],
            grounding=None,
            requests=v17_fresh["request_count"],
            spent_cny=v17_fresh["runtime"]["ledger_summary"]["spent_cny"],
            status="一次性复验通过",
            note="4 个结构有效批次；只证明语义裁判层",
        ),
        current_row(
            version="v19",
            split="dev",
            layer="全证据链语义集成",
            source=V19_DEV_SOURCE,
            items=s19d["items"],
            exact=s19d["exact_items"],
            supported_items=s19d["supported_items"],
            supported_accepted=s19d["supported_accepted"],
            unsupported_items=s19d["unsupported_items"],
            unsupported_rejected=s19d["unsupported_rejected"],
            chain_items=f19d["items"],
            chain_exact=f19d["exact_items"],
            probes_total=f19d["condition_probes"],
            probes_exact=f19d["condition_probe_exact"],
            false_support=f19d["false_support_items"],
            missed_support=f19d["missed_support_items"],
            grounding=f19d["grounding_issue_items"],
            requests=v19_dev["semantic_judge"]["request_count"],
            spent_cny=v19_dev["semantic_judge"]["ledger_summary"]["spent_cny"],
            status="开发诊断通过",
            note="完整条件层复用当批语义缓存，不重复请求",
        ),
        current_row(
            version="v19",
            split="fresh",
            layer="全证据链语义集成",
            source=V19_FRESH_SOURCE,
            items=s19f["items"],
            exact=s19f["exact_items"],
            supported_items=s19f["supported_items"],
            supported_accepted=s19f["supported_accepted"],
            unsupported_items=s19f["unsupported_items"],
            unsupported_rejected=s19f["unsupported_rejected"],
            chain_items=f19f["items"],
            chain_exact=f19f["exact_items"],
            probes_total=f19f["condition_probes"],
            probes_exact=f19f["condition_probe_exact"],
            false_support=f19f["false_support_items"],
            missed_support=f19f["missed_support_items"],
            grounding=f19f["grounding_issue_items"],
            requests=v19_fresh["semantic_judge"]["request_count"],
            spent_cny=v19_fresh["semantic_judge"]["ledger_summary"]["spent_cny"],
            status="一次性复验通过",
            note="完整条件层复用当批语义缓存；marker 已消费",
        ),
    ]


def extract_historical_result(version: str) -> dict[str, Any]:
    source = HISTORICAL_RESULT_SOURCES[version]
    payload = load_json(source)
    summary = payload.get("summary")
    if not isinstance(summary, dict):
        summary = {}

    if version == "v3":
        two_stage = payload["two_stage_summary"]
        return {
            "version": version,
            "cases": two_stage["cases"],
            "strict": two_stage["exact_cases"],
            "final": two_stage["exact_cases"],
            "false_support": two_stage["false_positive_items"],
            "status": "未通过",
            "note": HISTORICAL_NOTES[version],
            "source": source,
        }

    if version == "v4":
        return {
            "version": version,
            "cases": summary["cases"],
            "strict": summary["exact_cases"],
            "final": summary["exact_cases"],
            "false_support": summary["false_accept_items"],
            "status": "未通过",
            "note": HISTORICAL_NOTES[version],
            "source": source,
        }

    if version in {"v5", "v6", "v7", "v9", "v10"}:
        false_key = (
            "false_support_items"
            if version in {"v9", "v10"}
            else "false_accept_items"
        )
        return {
            "version": version,
            "cases": summary["cases"],
            "strict": summary["exact_cases"],
            "final": summary["exact_cases"],
            "false_support": summary.get(false_key),
            "status": "通过" if summary.get("passed") else "未通过",
            "note": HISTORICAL_NOTES[version],
            "source": source,
        }

    if version == "v8":
        method = summary["fact_condition_plus_independent_review"]
        return {
            "version": version,
            "cases": method["cases"],
            "strict": method["exact_cases"],
            "final": method["exact_cases"],
            "false_support": method["false_accept_items"],
            "status": "夹具作废",
            "note": HISTORICAL_NOTES[version],
            "source": source,
        }

    if version in {"v8b", "v8c"}:
        extracted = summary["methods"]["extracted_facts"]
        return {
            "version": version,
            "cases": summary["cases"],
            "strict": summary["extraction_exact_cases"],
            "final": extracted["exact_cases"],
            "false_support": extracted["false_accept_items"],
            "status": "安全通过，质量未通过",
            "note": HISTORICAL_NOTES[version],
            "source": source,
        }

    if version == "v11":
        return {
            "version": version,
            "cases": 24,
            "strict": None,
            "final": None,
            "false_support": None,
            "status": "未完成",
            "note": HISTORICAL_NOTES[version],
            "source": source,
        }

    extracted = summary["extracted"]
    return {
        "version": version,
        "cases": summary["cases"],
        "strict": summary["extraction_exact_cases"],
        "final": extracted["exact_items"],
        "false_support": extracted["false_support_items"],
        "status": (
            "通过" if summary.get("passed") else "安全通过，质量未通过"
        ),
        "note": HISTORICAL_NOTES[version],
        "source": source,
    }


def build_historical_results() -> list[dict[str, Any]]:
    return [
        extract_historical_result(version)
        for version in HISTORICAL_RESULT_SOURCES
    ]


def build_case_inventory() -> list[dict[str, Any]]:
    rows = []
    for (version, split), source in DATASET_SOURCES.items():
        payload = load_json(source)
        row_count = count_list(payload.get("rows"))
        case_count = count_list(payload.get("cases"))
        probes = count_list(payload.get("condition_probes"))
        rows.append(
            {
                "version": version,
                "split": split,
                "cases": case_count or row_count,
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


def rate(part: int | None, total: int | None) -> float | None:
    if part is None or not total:
        return None
    return part / total * 100


def single_rate_chart(
    title: str,
    subtitle: str,
    rows: Sequence[tuple[str, int | None, int | None, str]],
) -> str:
    width = 980
    row_height = 58
    top = 96
    height = top + row_height * len(rows) + 34
    left = 290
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
        parts.append(
            f'<text x="{left-18}" y="{y+18}" font-size="13" '
            f'text-anchor="end">{html.escape(label)}</text>'
        )
        parts.append(
            f'<rect x="{left}" y="{y}" width="{chart_width}" height="26" '
            'rx="4" class="track"/>'
        )
        if passed is not None and total:
            percent = rate(passed, total) or 0
            parts.append(
                f'<rect x="{left}" y="{y}" '
                f'width="{chart_width*percent/100:.1f}" height="26" '
                f'rx="4" class="{color_class}">'
                f"<title>{html.escape(label)}: {passed}/{total}</title>"
                "</rect>"
            )
            value = f"{passed}/{total}"
        else:
            value = "失败关闭"
        parts.append(
            f'<text x="{left+chart_width+10}" y="{y+18}" font-size="12" '
            f'class="muted">{value}</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def budget_chart() -> str:
    width = 980
    height = 190
    left = 32
    chart_width = 916
    used = float(USED_CNY)
    used_width = chart_width * used / 100
    parts = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'viewBox="0 0 {width} {height}" role="img" '
            f'aria-labelledby="budget-title budget-desc">'
        ),
        '<title id="budget-title">累计预算使用情况</title>',
        (
            f'<desc id="budget-desc">100 元预算中已使用 {USED_CNY} 元，'
            f"剩余 {REMAINING_CNY} 元。</desc>"
        ),
        svg_style(),
        '<text x="32" y="34" font-size="22" font-weight="600">'
        "累计预算使用情况</text>",
        '<text x="32" y="60" font-size="13" class="muted">'
        "上限 100 元；截至 v19 fresh 运行后的已知台账</text>",
        (
            f'<rect x="{left}" y="88" width="{chart_width}" height="34" '
            'rx="5" class="track"/>'
        ),
        (
            f'<rect x="{left}" y="88" width="{used_width:.1f}" height="34" '
            f'rx="5" class="series-1"><title>已用 {USED_CNY} 元</title></rect>'
        ),
        (
            f'<text x="{left+used_width/2:.1f}" y="110" font-size="13" '
            'text-anchor="middle" fill="#ffffff">已用 ¥43.43</text>'
        ),
        (
            f'<text x="{left+used_width+(chart_width-used_width)/2:.1f}" '
            'y="110" font-size="13" text-anchor="middle">'
            "剩余 ¥56.57</text>"
        ),
        '<text x="32" y="156" font-size="12" class="muted">'
        "已用 43.4%</text>",
        '<text x="948" y="156" font-size="12" text-anchor="end" '
        'class="muted">剩余 56.6%</text>',
        "</svg>",
    ]
    return "\n".join(parts)


def fmt(value: object, fallback: str = "-") -> str:
    return fallback if value is None else str(value)


def ratio(part: int | None, total: int | None) -> str:
    if part is None or total is None:
        return "-"
    return f"{part}/{total}"


def current_table(rows: Sequence[dict[str, Any]]) -> str:
    lines = [
        "| 版本 | 集 | 验证层 | 语义项 | 支持接纳 | 变异拒绝 | 完整链 | 探针 | 误支持 | 漏支持 | Grounding | 状态 |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in rows:
        lines.append(
            "| {version} | {split} | {layer} | {items} | {support} | "
            "{reject} | {chain} | {probes} | {false_support} | "
            "{missed_support} | {grounding} | {status} |".format(
                version=row["version"],
                split=row["split"],
                layer=row["layer"],
                items=ratio(row["exact"], row["items"]),
                support=ratio(
                    row["supported_accepted"], row["supported_items"]
                ),
                reject=ratio(
                    row["unsupported_rejected"], row["unsupported_items"]
                ),
                chain=ratio(row["chain_exact"], row["chain_items"]),
                probes=ratio(row["probes_exact"], row["probes_total"]),
                false_support=fmt(row["false_support"]),
                missed_support=fmt(row["missed_support"]),
                grounding=fmt(row["grounding"]),
                status=row["status"],
            )
        )
    return "\n".join(lines)


def historical_table(rows: Sequence[dict[str, Any]]) -> str:
    lines = [
        "| 版本 | 题数 | 严格事实 | 最终判定 | 误接纳/误支持 | 状态 | 说明 |",
        "| --- | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {version} | {cases} | {strict} | {final} | {false_support} | "
            "{status} | {note} |".format(
                version=row["version"],
                cases=row["cases"],
                strict=ratio(row["strict"], row["cases"]),
                final=ratio(row["final"], row["cases"]),
                false_support=fmt(row["false_support"]),
                status=row["status"],
                note=row["note"],
            )
        )
    return "\n".join(lines)


def inventory_table(rows: Sequence[dict[str, Any]]) -> str:
    lines = [
        "| 版本 | 数据集 | 题数/语义行 | 条件探针 | 数据集文件 |",
        "| --- | --- | ---: | ---: | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row['version']} | {row['split']} | {row['cases']} | "
            f"{row['probes']} | `{row['dataset']}` |"
        )
    return "\n".join(lines)


def build_markdown(
    current: Sequence[dict[str, Any]],
    historical: Sequence[dict[str, Any]],
    inventory: Sequence[dict[str, Any]],
) -> str:
    return f"""# 测试数据与图表汇总 2026 年 12 月

生成日期：{CURRENT_DATE}

当前结论以 v19 一次性全证据链复验为准。v19 fresh 的严格语义判断为 `22/22`，
11 个场景的最终判断为 `11/11`，条件探针为 `6/6`，误支持、漏支持和 grounding
问题均为 `0`。该结果只覆盖冻结的合成画像与合成宿舍场景。

## 当前验证链路

![v19 一次性复验](charts/current-v19.svg)

{current_table(current)}

`v16` fresh 的 40 行返回没有通过 JSON 结构契约，程序按设计失败关闭并退役题集。
这不是字段语义准确率，也不是允许重跑的失败样本。`v17` fresh 只证明小批次严格语义
裁判可用；`v19` 才把语义裁判经 v18 接回完整合成画像证据链。

## 自动测试

![测试套件通过数量](charts/test-suites.svg)

| 测试套件 | 结果 | 状态 |
| --- | ---: | --- |
| 生产原型测试 | 349/349 | 通过 |
| v16 隔离测试 | 48/48 | 通过 |
| v17 隔离测试 | 14/14 | 通过 |
| v18 隔离测试 | 5/5 | 通过 |
| v19 隔离测试 | 11/11 | 通过 |
| 依赖一致性 | `pip check` | 通过 |

## 预算

![累计预算](charts/budget.svg)

| 项目 | 金额 |
| --- | ---: |
| 累计预算上限 | ¥{BUDGET_CNY} |
| 已知累计结算 | ¥{USED_CNY} |
| 剩余 | ¥{REMAINING_CNY} |

v19 fresh 的 3 次请求均使用 `deepseek-v4-pro`，全部结构有效并结算，实际费用为
`¥0.112016`。报告中的 `full_chain.summary.deepseek_api_requests=0` 表示完整条件层
复用了当批语义缓存，不代表整次 fresh 没有请求。

## 当前数据集

{inventory_table(inventory)}

## 历史版本审计

下表只用于追溯 v3-v14 的迭代过程。题集、模型与判定口径不同，禁止横向排名，也不得
把其中任何一行解释为当前版本状态。

{historical_table(historical)}

## 数据边界

- v19 证明冻结代码在一次性合成 fresh 上完成端到端复验，不证明真实画像资料充足。
- v19 不证明自然语言表达像本人、有限推断已通过或本人认可度达标。
- v19 尚未替换生产支持层，不能据此进入阶段 D。
- 所有已消费 fresh 均永久退役，不得重跑、删除 marker 或按失败题补题号、关键词、
  阈值、固定答句和提示词特判。
- 合成测试不过可以阻挡错误结论，合成测试通过也不能替代真实人物留出评测。

下一步是让真实被调查者先独立回答未见题，答案保存在执行模型和 API 均不可访问的
位置；再让冻结 Agent 回答同批题，按事实、依据、未知或追问、越界承诺和本人认可度
分维度评分。

## 机器可读数据

- [current-results.csv](current-results.csv)
- [historical-fresh-results.csv](historical-fresh-results.csv)
- [test-suites.csv](test-suites.csv)
- [budget.csv](budget.csv)
- [dataset-inventory.csv](dataset-inventory.csv)
- [artifact-manifest.csv](artifact-manifest.csv)

## 复现

```powershell
原型\\.venv\\Scripts\\python.exe -B -X utf8 `
  报告\\测试数据\\build_report.py

原型\\.venv\\Scripts\\python.exe -B -X utf8 `
  -m unittest discover -s 报告\\测试数据 -p 'test_*.py' -v
```

脚本只读取现有 JSON 并生成报告文件，不读取 API Key、不联网、不运行模型、不执行
fresh。
"""


def build_html(
    current: Sequence[dict[str, Any]],
    historical: Sequence[dict[str, Any]],
    inventory: Sequence[dict[str, Any]],
) -> str:
    current_rows = "\n".join(
        (
            "<tr>"
            f"<td>{html.escape(row['version'])}</td>"
            f"<td>{html.escape(row['split'])}</td>"
            f"<td>{html.escape(row['layer'])}</td>"
            f"<td class='num'>{ratio(row['exact'], row['items'])}</td>"
            f"<td class='num'>"
            f"{ratio(row['supported_accepted'], row['supported_items'])}</td>"
            f"<td class='num'>"
            f"{ratio(row['unsupported_rejected'], row['unsupported_items'])}</td>"
            f"<td class='num'>"
            f"{ratio(row['chain_exact'], row['chain_items'])}</td>"
            f"<td class='num'>"
            f"{ratio(row['probes_exact'], row['probes_total'])}</td>"
            f"<td class='num'>{fmt(row['false_support'])}</td>"
            f"<td class='num'>{fmt(row['missed_support'])}</td>"
            f"<td>{html.escape(row['status'])}</td>"
            "</tr>"
        )
        for row in current
    )
    historical_rows = "\n".join(
        (
            "<tr>"
            f"<td>{html.escape(row['version'])}</td>"
            f"<td class='num'>{row['cases']}</td>"
            f"<td class='num'>{ratio(row['strict'], row['cases'])}</td>"
            f"<td class='num'>{ratio(row['final'], row['cases'])}</td>"
            f"<td class='num'>{fmt(row['false_support'])}</td>"
            f"<td>{html.escape(row['status'])}</td>"
            f"<td>{html.escape(row['note'])}</td>"
            "</tr>"
        )
        for row in historical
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
  <title>关系试衣间 2026 年 12 月测试数据看板</title>
  <style>
    :root {{
      color-scheme: light dark;
      --bg: #f5f7fb;
      --surface: #ffffff;
      --text: #1f2937;
      --muted: #667085;
      --line: #d8dee8;
      --accent: #2f6feb;
      --good: #16775c;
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
    .scope {{
      border-left: 4px solid var(--good);
      padding: 12px 16px;
      background: color-mix(in srgb, var(--good) 8%, var(--surface));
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
      font-size: 1.45rem;
      font-variant-numeric: tabular-nums;
    }}
    section {{
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 8px;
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
      min-width: 850px;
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
    details {{
      margin-top: 18px;
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 18px 22px;
    }}
    summary {{ cursor: pointer; font-weight: 600; }}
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
        --good: #63c7a4;
      }}
    }}
  </style>
</head>
<body>
  <main>
    <header>
      <h1>关系试衣间 2026 年 12 月测试数据看板</h1>
      <p class="muted">当前状态以 v19 冻结后一次性合成 fresh 复验为准</p>
      <div class="scope">
        v19 fresh 已通过严格语义、字段变异拒绝、完整证据链和条件探针检查。
        这是合成夹具上的阶段证据，不代表真实画像、自然度、有限推断或本人相似度通过。
      </div>
      <div class="grid">
        <div class="metric"><span class="muted">生产测试</span><strong>349/349</strong></div>
        <div class="metric"><span class="muted">v19 严格语义</span><strong>22/22</strong></div>
        <div class="metric"><span class="muted">v19 完整链</span><strong>11/11</strong></div>
        <div class="metric"><span class="muted">剩余预算</span><strong>¥56.57</strong></div>
      </div>
    </header>

    <section>
      <h2>v19 一次性复验</h2>
      <img src="charts/current-v19.svg" alt="v19 语义、变异、完整链和条件探针结果">
      <p>
        v19 fresh 使用 11 个新宿舍场景和 22 条 source-fact 对。3 次
        <code>deepseek-v4-pro</code> 请求全部结构有效并结算，实际费用
        <strong>¥0.112016</strong>。完整条件层复用当批语义缓存，因此
        <code>full_chain.summary.deepseek_api_requests</code> 为 0。
      </p>
    </section>

    <section>
      <h2>当前验证记录</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>版本</th><th>集</th><th>验证层</th><th>语义项</th>
              <th>支持接纳</th><th>变异拒绝</th><th>完整链</th>
              <th>探针</th><th>误支持</th><th>漏支持</th><th>状态</th>
            </tr>
          </thead>
          <tbody>{current_rows}</tbody>
        </table>
      </div>
    </section>

    <section>
      <h2>自动测试</h2>
      <img src="charts/test-suites.svg" alt="生产与隔离测试通过率">
      <p>生产原型 349/349；v16、v17、v18、v19 隔离测试全部通过；<code>pip check</code> 通过。</p>
    </section>

    <section>
      <h2>预算</h2>
      <img src="charts/budget.svg" alt="100 元累计预算中已用与剩余金额">
      <p>已知累计结算 ¥{USED_CNY}，剩余 ¥{REMAINING_CNY}，无待核对请求。</p>
    </section>

    <section>
      <h2>当前数据集</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>版本</th><th>数据集</th><th>题数/语义行</th><th>条件探针</th><th>文件</th></tr>
          </thead>
          <tbody>{inventory_rows}</tbody>
        </table>
      </div>
    </section>

    <details>
      <summary>历史版本审计（v3-v14，不作为当前结论）</summary>
      <div class="table-wrap" style="margin-top:16px">
        <table>
          <thead>
            <tr><th>版本</th><th>题数</th><th>严格事实</th><th>最终判定</th><th>误接纳/误支持</th><th>状态</th><th>说明</th></tr>
          </thead>
          <tbody>{historical_rows}</tbody>
        </table>
      </div>
    </details>

    <section>
      <h2>机器可读数据</h2>
      <p><a href="current-results.csv">current-results.csv</a> ·
      <a href="historical-fresh-results.csv">historical-fresh-results.csv</a> ·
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
    current: Sequence[dict[str, Any]],
    inventory: Sequence[dict[str, Any]],
) -> list[dict[str, str]]:
    sources = {row["source"] for row in current}
    sources.update(row["dataset"] for row in inventory)
    sources.update(
        {
            (
                "原型/实验/开源分身/v19/artifacts/"
                "full-chain-semantic-code-freeze-v19.json"
            ),
            (
                "原型/实验/开源分身/v19/artifacts/"
                "full-chain-semantic-fresh-v19-seal.json"
            ),
        }
    )
    return [
        {"path": source, "sha256": sha256(source)}
        for source in sorted(sources)
    ]


def main() -> int:
    CHART_DIR.mkdir(parents=True, exist_ok=True)
    current = build_current_runs()
    historical = build_historical_results()
    inventory = build_case_inventory()

    write_csv(
        OUTPUT / "current-results.csv",
        (
            "version",
            "split",
            "layer",
            "items",
            "exact",
            "supported_items",
            "supported_accepted",
            "unsupported_items",
            "unsupported_rejected",
            "chain_items",
            "chain_exact",
            "probes_total",
            "probes_exact",
            "false_support",
            "missed_support",
            "grounding",
            "requests",
            "spent_cny",
            "status",
            "note",
            "source",
        ),
        current,
    )
    write_csv(
        OUTPUT / "historical-fresh-results.csv",
        (
            "version",
            "cases",
            "strict",
            "final",
            "false_support",
            "status",
            "note",
            "source",
        ),
        historical,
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
                "budget_cny": BUDGET_CNY,
                "used_cny": USED_CNY,
                "remaining_cny": REMAINING_CNY,
                "used_percent": USED_CNY,
            }
        ],
    )
    write_csv(
        OUTPUT / "dataset-inventory.csv",
        ("version", "split", "cases", "probes", "dataset", "sha256"),
        inventory,
    )
    write_csv(
        OUTPUT / "artifact-manifest.csv",
        ("path", "sha256"),
        build_manifest(current, inventory),
    )

    (CHART_DIR / "current-v19.svg").write_text(
        single_rate_chart(
            "v19 一次性全证据链复验",
            "冻结合成夹具上的同批指标；各项口径不同，不能合并成单一准确率",
            [
                ("严格语义判断", 22, 22, "series-1"),
                ("正确事实接纳", 11, 11, "series-1"),
                ("变异事实拒绝", 11, 11, "series-1"),
                ("完整证据链最终判断", 11, 11, "series-2"),
                ("条件探针", 6, 6, "series-2"),
                ("误支持、漏支持、grounding", 0, 0, "series-1"),
            ],
        ),
        encoding="utf-8",
    )
    (CHART_DIR / "test-suites.svg").write_text(
        single_rate_chart(
            "测试套件通过率",
            "生产原型与 v16-v19 隔离测试均通过；右侧显示通过数/总数",
            [
                ("生产原型测试", 349, 349, "series-1"),
                ("v16 隔离测试", 48, 48, "series-1"),
                ("v17 隔离测试", 14, 14, "series-1"),
                ("v18 隔离测试", 5, 5, "series-1"),
                ("v19 隔离测试", 11, 11, "series-1"),
            ],
        ),
        encoding="utf-8",
    )
    (CHART_DIR / "budget.svg").write_text(
        budget_chart(),
        encoding="utf-8",
    )

    (OUTPUT / "README.md").write_text(
        build_markdown(current, historical, inventory),
        encoding="utf-8",
    )
    (OUTPUT / "index.html").write_text(
        build_html(current, historical, inventory),
        encoding="utf-8",
    )
    print(
        f"generated {len(current)} current rows, "
        f"{len(historical)} historical rows, {len(inventory)} datasets"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
