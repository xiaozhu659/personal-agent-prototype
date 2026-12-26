"""Build a static side-by-side review page for the fixed three probe cases."""

from __future__ import annotations

import argparse
from html import escape
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SHARED = HERE.parent
PROTOTYPE = HERE.parents[2]
for directory in (
    PROTOTYPE,
    HERE.parent / "v22",
    HERE.parent / "v26",
    HERE.parent / "v27",
    HERE.parent / "v28",
    HERE.parent / "v29",
    HERE.parent / "v31",
    HERE.parent / "v32",
    HERE.parent / "v33",
    HERE.parent / "v34",
    HERE.parent / "v35",
    HERE.parent / "v36",
    HERE.parent / "v37",
    HERE.parent / "v38",
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
if str(HERE) in sys.path:
    sys.path.remove(str(HERE))
sys.path.insert(0, str(HERE))

from v38_cases import context_payload, development_cases
from v40_fixtures import fixtures
from v40_protocol import answer_trace


ARTIFACTS = HERE / "artifacts"
DEFAULT_V38 = (
    SHARED / "探针" / "v38-generation-three-v1" / "artifacts"
    / "generation-three-20261219T032435526625Z.json"
)
DEFAULT_V39 = (
    SHARED / "探针" / "v39-answer-organization-three-v1" / "artifacts"
    / "generation-three-20261221T090942534344Z.json"
)
DEFAULT_OUTPUT = ARTIFACTS / "interaction-review-v1.html"
IDS = ("V38D04", "V38D05", "V38D07")


def _report_row(report: dict, case_id: str) -> dict:
    return next(row for row in report["rows"] if row["id"] == case_id)


def _model_column(label: str, row: dict) -> dict:
    valid = row.get("candidate_valid") is True
    candidate = row.get("candidate") or {}
    return {
        "label": label,
        "source": "真实模型开发小样",
        "valid": valid,
        "status": row.get("candidate_code", "UNKNOWN"),
        "text": row.get("rendered") if valid else None,
        "chars": len(row.get("rendered") or "") if valid else None,
        "claims": len(candidate.get("claims", [])) if valid else None,
        "attention": (
            row.get("naturalness_diagnostics", {}).get("attention_codes", [])
            if isinstance(row.get("naturalness_diagnostics"), dict)
            else []
        ),
    }


def build_data(v38_path: Path, v39_path: Path) -> list[dict]:
    v38 = json.loads(v38_path.read_text(encoding="utf-8"))
    v39 = json.loads(v39_path.read_text(encoding="utf-8"))
    cases = {row["id"]: row for row in development_cases()}
    v40 = fixtures()
    items = []
    for case_id in IDS:
        ctx = context_payload(cases[case_id])
        trace = answer_trace(v40[case_id], ctx)
        items.append({
            "id": case_id,
            "category": cases[case_id]["category"],
            "question": cases[case_id]["question"],
            "columns": [
                _model_column("v38", _report_row(v38, case_id)),
                _model_column("v39", _report_row(v39, case_id)),
                {
                    "label": "v40",
                    "source": "手工契约夹具，不是模型输出",
                    "valid": True,
                    "status": "CONTRACT_FIXTURE",
                    "text": trace["rendered"],
                    "chars": trace["rendered_chars"],
                    "claims": trace["visible_explanatory_paragraphs"],
                    "attention": [
                        "混合依据只形成一段判断",
                    ] if trace["judgment_basis_counts"] else [],
                    "detail": {
                        "direct": trace["direct_kind"],
                        "support": trace["support_kind"],
                        "next": trace["next_kind"],
                        "anchors": trace["fact_anchors"],
                    },
                },
            ],
        })
    return items


def _column_html(column: dict) -> str:
    if column["valid"]:
        body = (
            '<p class="answer">'
            f'{escape(column["text"])}'
            "</p>"
        )
        meta = [
            f"{column['chars']} 字",
            (
                f"{column['claims']} 个解释段"
                if column["label"] == "v40"
                else f"{column['claims']} 个声明"
            ),
        ]
    else:
        body = (
            '<p class="denied">主机未接纳：'
            f'{escape(column["status"])}</p>'
        )
        meta = ["没有可展示正文"]
    attention = "".join(
        f'<span class="flag">{escape(item)}</span>'
        for item in column["attention"]
    )
    detail = ""
    if column.get("detail"):
        def shown(value):
            return "无" if value is None else str(value)

        detail = (
            '<dl class="trace">'
            f"<div><dt>direct</dt><dd>{escape(shown(column['detail']['direct']))}</dd></div>"
            f"<div><dt>support</dt><dd>{escape(shown(column['detail']['support']))}</dd></div>"
            f"<div><dt>next</dt><dd>{escape(shown(column['detail']['next']))}</dd></div>"
            f"<div><dt>anchors</dt><dd>{escape(shown(column['detail']['anchors']))}</dd></div>"
            "</dl>"
        )
    return (
        '<section class="column">'
        '<header class="column-head">'
        f'<h3>{escape(column["label"])}</h3>'
        f'<span>{escape(column["source"])}</span>'
        "</header>"
        f"{body}"
        f'<p class="meta">{" · ".join(escape(item) for item in meta)}</p>'
        f'<div class="flags">{attention}</div>'
        f"{detail}"
        "</section>"
    )


def render_html(items: list[dict]) -> str:
    sections = []
    for item in items:
        sections.append(
            '<article class="case">'
            '<header class="case-head">'
            f'<p class="case-id">{escape(item["id"])} · {escape(item["category"])}</p>'
            f'<h2>{escape(item["question"])}</h2>'
            "</header>"
            '<div class="compare">'
            + "".join(_column_html(column) for column in item["columns"])
            + "</div></article>"
        )
    return """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'none'; font-src 'none'; connect-src 'none'; script-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'">
<title>个人 Agent 回答组织并排审阅</title>
<style>
:root{--paper:#f6f5ef;--ink:#17211f;--muted:#5d6864;--line:#cbd2cd;--teal:#0f665b;--amber:#9a5b12;--rust:#a33d2a}
*{box-sizing:border-box}
html{overflow-wrap:anywhere}
body{margin:0;background:var(--paper);color:var(--ink);font-family:"Microsoft YaHei","PingFang SC",system-ui,sans-serif;line-height:1.65}
main{max-width:1480px;margin:0 auto;padding:28px 24px 48px}
.masthead{border-bottom:2px solid var(--teal);padding-bottom:18px;margin-bottom:18px}
h1{font-size:28px;line-height:1.25;margin:0 0 8px}
.lede{margin:0;color:var(--muted);max-width:900px}
.notice{border-left:5px solid var(--amber);padding:10px 14px;margin:0 0 24px;background:#fff7e8;color:#55360f}
.case{background:#fff;border:1px solid var(--line);border-radius:6px;margin:0 0 22px;overflow:hidden}
.case-head{padding:16px 18px;border-bottom:1px solid var(--line);background:#eef3ef}
.case-id{margin:0 0 4px;color:var(--teal);font-weight:700;font-size:13px}
h2{font-size:18px;line-height:1.45;margin:0}
.compare{display:grid;grid-template-columns:repeat(3,minmax(0,1fr))}
.column{padding:16px 18px 18px;min-width:0;border-right:1px solid var(--line)}
.column:last-child{border-right:0}
.column-head{display:flex;align-items:baseline;justify-content:space-between;gap:8px;border-bottom:1px solid var(--line);padding-bottom:7px}
h3{font-size:20px;margin:0;color:var(--teal)}
.column-head span{font-size:12px;color:var(--muted);text-align:right}
.answer{margin:14px 0;font-size:15px;overflow-wrap:anywhere}
.denied{margin:14px 0;color:var(--rust);font-weight:700}
.meta{margin:0;color:var(--muted);font-size:13px}
.flags{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px;min-height:24px}
.flag{font-size:11px;line-height:1.4;padding:3px 6px;border:1px solid #d5b790;border-radius:4px;color:#6d4213;background:#fff8ed;overflow-wrap:anywhere}
.trace{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px 12px;margin:14px 0 0;padding-top:10px;border-top:1px dashed var(--line);font-size:12px}
.trace div{min-width:0}
.trace dt{color:var(--muted)}
.trace dd{margin:0;font-weight:700;overflow-wrap:anywhere}
@media(max-width:900px){.compare{grid-template-columns:1fr}.column{border-right:0;border-bottom:1px solid var(--line)}.column:last-child{border-bottom:0}}
@media(max-width:520px){main{padding:18px 12px 32px}h1{font-size:23px}.case-head,.column{padding-left:13px;padding-right:13px}.column-head{align-items:flex-start;flex-direction:column}.column-head span{text-align:left}}
</style>
</head>
<body>
<main>
<header class="masthead">
<h1>个人 Agent 回答组织并排审阅</h1>
<p class="lede">固定三题对照。v38、v39 是已保存的真实模型开发输出；v40 是本轮手工编写的合同夹具。</p>
</header>
<p class="notice">v40 尚不是真实模型输出。此页只展示封闭结构预期形成的样子，不能证明模型会遵守新合同。</p>
__SECTIONS__
</main>
</body>
</html>
""".replace("__SECTIONS__", "\n".join(sections))


def write_page(
    v38_path: Path = DEFAULT_V38,
    v39_path: Path = DEFAULT_V39,
    output: Path = DEFAULT_OUTPUT,
) -> dict:
    html = render_html(build_data(v38_path, v39_path))
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(html)
    return {
        "output": str(output),
        "bytes": output.stat().st_size,
        "format": "v40-static-interaction-review-v1",
        "contains_model_output_for_v40": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v38-report", type=Path, default=DEFAULT_V38)
    parser.add_argument("--v39-report", type=Path, default=DEFAULT_V39)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    print(json.dumps(write_page(
        args.v38_report, args.v39_report, args.output,
    ), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["build_data", "render_html", "write_page"]
