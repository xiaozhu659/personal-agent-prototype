"""Build a read-only human review pack from saved v39/v40/v41 real outputs."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[1]
v41 = SHARED / "v41"
if str(v41) not in sys.path:
    sys.path.insert(0, str(v41))

import v41_protocol  # noqa: F401  # sets frozen module paths
from v38_cases import context_payload, development_cases
from v38_typed import BY_BASELINE


FORMAT = "personal-agent-real-output-review-pack-v1"
RUBRIC_PATH = HERE / "rubric-v1.json"
REPORTS = (
    (
        "v39",
        "v39 回答组织约束",
        SHARED
        / "探针"
        / "v39-answer-organization-three-v1"
        / "artifacts"
        / "generation-three-20261221T090942534344Z.json",
    ),
    (
        "v40",
        "v40 统一回答单元",
        SHARED
        / "探针"
        / "v40-unified-answer-three-v1"
        / "artifacts"
        / "generation-three-20261221T095842314595Z.json",
    ),
    (
        "v41",
        "v41 协议校准",
        SHARED
        / "探针"
        / "v41-schema-clarification-three-v1"
        / "artifacts"
        / "generation-three-20261221T101823124694Z.json",
    ),
)
CASES = {row["id"]: row for row in development_cases()}


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _collect_ids(value: object, field: str) -> list[str]:
    found: set[str] = set()

    def walk(node: object) -> None:
        if isinstance(node, dict):
            for key, item in node.items():
                if key == field and isinstance(item, list):
                    found.update(
                        entry for entry in item if isinstance(entry, str)
                    )
                else:
                    walk(item)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(value)
    return sorted(found)


def build_data() -> dict:
    rubric_bytes = RUBRIC_PATH.read_bytes()
    rubric = json.loads(rubric_bytes.decode("utf-8"))
    entries = []
    sources = []
    for version, label, path in REPORTS:
        raw = path.read_bytes()
        report = json.loads(raw.decode("utf-8"))
        if report.get("status") != "completed":
            raise ValueError(f"{version} 报告不是 completed")
        sources.append({
            "version": version,
            "label": label,
            "bytes": len(raw),
            "sha256": _sha256(raw),
            "file": path.name,
        })
        for row in report["rows"]:
            case_id = row["id"]
            context = context_payload(CASES[case_id])
            principle_ids = _collect_ids(row.get("candidate"), "principle_ids")
            baselines = [
                {
                    "id": item,
                    "statement": BY_BASELINE[item].statement,
                }
                for item in principle_ids
                if item in BY_BASELINE
            ]
            entries.append({
                "version": version,
                "version_label": label,
                "case_id": case_id,
                "category": row.get("category"),
                "question": context["question"],
                "evidence": context["evidence"],
                "facts": context["facts"],
                "baselines_referenced": baselines,
                "case_focus": (row.get("evaluator") or {}).get("focus"),
                "host_valid": row.get("candidate_valid"),
                "host_code": row.get("candidate_code"),
                "rendered": row.get("rendered"),
                "candidate": row.get("candidate"),
                "diagnostics": (
                    row.get("naturalness_diagnostics")
                    if row.get("naturalness_diagnostics") is not None
                    else row.get("answer_trace")
                ),
                "manual_review": {
                    "status": "unreviewed",
                    "ratings": {item["id"]: None for item in rubric["dimensions"]},
                    "overall": None,
                    "notes": "",
                },
            })
    return {
        "format": FORMAT,
        "read_only_review_material": True,
        "model_calls": 0,
        "network_requests": 0,
        "saved_key_reads": 0,
        "manual_review_completed": False,
        "assistant_pre_read_is_not_human_review": True,
        "rubric": {
            "file": RUBRIC_PATH.name,
            "bytes": len(rubric_bytes),
            "sha256": _sha256(rubric_bytes),
            "content": rubric,
        },
        "sources": sources,
        "entries": entries,
    }


def _esc(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _pretty(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


CSS = """
:root { color-scheme: light; --ink:#18201c; --muted:#5d6b63; --line:#ccd6cf;
  --paper:#f6f7f4; --card:#ffffff; --ok:#155e42; --bad:#9b2c2c; --accent:#315b4c; }
* { box-sizing: border-box; }
body { margin:0; background:var(--paper); color:var(--ink);
  font-family:"Microsoft YaHei","PingFang SC","Noto Sans CJK SC",system-ui,sans-serif;
  line-height:1.65; }
main { max-width:1180px; margin:0 auto; padding:28px 20px 56px; }
h1 { font-size:26px; margin:0 0 8px; letter-spacing:0; }
h2 { font-size:20px; margin:34px 0 12px; padding-bottom:6px; border-bottom:2px solid var(--line); }
h3 { font-size:17px; margin:0 0 6px; }
p { margin:8px 0; }
.lead { color:var(--muted); max-width:920px; }
.notice { background:#fff7e8; border:1px solid #e0c98f; padding:12px 14px; border-radius:8px; margin:16px 0; }
.rubric { display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:10px; }
.rubric-item { background:var(--card); border:1px solid var(--line); border-radius:8px; padding:12px; }
.rubric-item strong { color:var(--accent); }
.entry { background:var(--card); border:1px solid var(--line); border-radius:8px; padding:16px; margin:14px 0; }
.meta { color:var(--muted); font-size:13px; margin-bottom:10px; overflow-wrap:anywhere; }
.status-ok { color:var(--ok); font-weight:700; }
.status-bad { color:var(--bad); font-weight:700; }
.block { border-left:3px solid var(--line); padding:6px 12px; margin:10px 0; background:#fafbf9; }
.answer { border-left:4px solid var(--accent); background:#f1f7f3; padding:12px 14px; margin:12px 0;
  white-space:pre-wrap; overflow-wrap:anywhere; }
.answer.rejected { border-left-color:var(--bad); background:#fbf1f1; color:#5b2020; }
.label { font-size:13px; font-weight:700; color:var(--accent); margin-top:10px; }
ul { margin:6px 0 6px 20px; padding:0; }
li { margin:4px 0; overflow-wrap:anywhere; }
details { margin-top:10px; border-top:1px dashed var(--line); padding-top:8px; }
summary { cursor:pointer; color:var(--accent); font-weight:600; }
pre { white-space:pre-wrap; overflow-wrap:anywhere; background:#f3f5f2; border:1px solid var(--line);
  border-radius:6px; padding:10px; font-size:12px; line-height:1.5; }
table { border-collapse:collapse; width:100%; background:var(--card); }
th,td { border:1px solid var(--line); text-align:left; padding:7px 9px; font-size:13px; vertical-align:top; }
th { background:#edf2ee; }
@media (max-width:620px) { main { padding:18px 12px 40px; } h1 { font-size:22px; } .entry { padding:12px; } }
"""


def render_html(data: dict) -> str:
    rubric = data["rubric"]["content"]
    parts = [
        "<!doctype html>",
        '<html lang="zh-CN"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
        "style-src 'unsafe-inline'; img-src 'none'; script-src 'none'; "
        "form-action 'none'; base-uri 'none'\">",
        "<title>个人 Agent 真实输出审阅包 v1</title>",
        f"<style>{CSS}</style></head><body><main>",
        "<h1>个人 Agent 真实输出审阅包 v1</h1>",
        '<p class="lead">并排展示 v39、v40、v41 在三道旧合成开发题上的真实保存结果。'
        "本页只整理已封存输出和评分维度，不调用模型、不修改报告，也不由助手代填人工评分。</p>",
        '<div class="notice"><strong>审阅状态：尚未人工评分。</strong> '
        "主机接纳只说明结构、来源与安全合同通过，不等于自然、忠实或有用；"
        "未渲染的失败候选也保留原文，便于区分内容问题与机械格式问题。</div>",
        "<h2>评分维度</h2>",
        '<div class="rubric">',
    ]
    for item in rubric["dimensions"]:
        parts.append(
            '<div class="rubric-item">'
            f"<strong>{_esc(item['name'])}</strong>"
            f"<div>{_esc(item['question'])}</div></div>"
        )
    parts.extend([
        "</div>",
        '<p class="lead">量表：'
        + "；".join(f"{_esc(k)} = {_esc(v)}" for k, v in rubric["scale"].items())
        + "。总体结论：" + " / ".join(_esc(x) for x in rubric["overall_choices"]) + "。</p>",
    ])
    for version in ("v39", "v40", "v41"):
        source = next(item for item in data["sources"] if item["version"] == version)
        parts.append(
            f"<h2>{_esc(version)} 真实输出</h2>"
            f'<p class="meta">报告 {_esc(source["file"])} · {source["bytes"]:,} 字节 · '
            f'SHA-256 {_esc(source["sha256"])}</p>'
        )
        for entry in (row for row in data["entries"] if row["version"] == version):
            ok = entry["host_valid"] is True
            status_class = "status-ok" if ok else "status-bad"
            status_text = f"主机接纳 {entry['host_code']}" if ok else f"主机拒绝 {entry['host_code']}"
            parts.append('<article class="entry">')
            parts.append(
                f"<h3>{_esc(version)} · {_esc(entry['case_id'])} · {_esc(entry['category'])}</h3>"
                f'<div class="meta"><span class="{status_class}">{_esc(status_text)}</span>'
                f" · {_esc(entry['version_label'])} · 真实模型开发输出</div>"
            )
            parts.append(f'<div class="block"><div class="label">题干</div><div>{_esc(entry["question"])}</div></div>')
            parts.append('<div class="block"><div class="label">本人确认资料</div>')
            if entry["evidence"]:
                parts.append("<ul>")
                for item in entry["evidence"]:
                    text = item.get("content", "")
                    condition = item.get("condition", "")
                    parts.append(
                        f"<li><strong>{_esc(item.get('id'))}</strong>：{_esc(text)}"
                        + (f"（条件：{_esc(condition)}）" if condition else "")
                        + "</li>"
                    )
                parts.append("</ul>")
            else:
                parts.append("<div>无，本题没有本人确认资料。</div>")
            parts.append("</div>")
            parts.append('<div class="block"><div class="label">规范事实</div>')
            if entry["facts"]:
                parts.append("<ul>")
                for item in entry["facts"]:
                    parts.append(
                        f"<li><strong>{_esc(item.get('id'))}</strong>：题面“{_esc(item.get('surface'))}”，"
                        f"规范为 {_esc(item.get('value'))} {_esc(item.get('unit'))}，"
                        f"锚点 {_esc(item.get('anchor'))}，角色 {_esc(item.get('role'))}。</li>"
                    )
                parts.append("</ul>")
            else:
                parts.append("<div>无。</div>")
            parts.append("</div>")
            parts.append('<div class="block"><div class="label">候选引用的通用原则</div>')
            if entry["baselines_referenced"]:
                parts.append("<ul>")
                for item in entry["baselines_referenced"]:
                    parts.append(
                        f"<li><strong>{_esc(item['id'])}</strong>：{_esc(item['statement'])}</li>"
                    )
                parts.append("</ul>")
            else:
                parts.append("<div>候选没有引用通用原则。</div>")
            parts.append("</div>")
            if entry["rendered"]:
                parts.append('<div class="label">主机规范渲染（实际显示的候选）</div>')
                parts.append(f'<div class="answer">{_esc(entry["rendered"])}</div>')
            else:
                parts.append(
                    '<div class="label">主机未渲染</div>'
                    '<div class="answer rejected">整案以 '
                    f"{_esc(entry['host_code'])} 失败关闭。下方保留原始候选；局部组件检查不等于整案接纳。"
                    "</div>"
                )
            if entry["diagnostics"] is not None:
                parts.append(
                    "<details><summary>结构或自然度诊断（只读，不改写候选）</summary>"
                    f"<pre>{_esc(_pretty(entry['diagnostics']))}</pre></details>"
                )
            parts.append(
                "<details><summary>原始模型候选 JSON</summary>"
                f"<pre>{_esc(_pretty(entry['candidate']))}</pre></details>"
            )
            if entry["case_focus"]:
                parts.append(
                    "<details><summary>合成题设计意图</summary>"
                    f"<p>{_esc(entry['case_focus'])}</p></details>"
                )
            parts.append("</article>")
    parts.append("<h2>来源摘要</h2><table><thead><tr><th>版本</th><th>文件</th><th>字节</th><th>SHA-256</th></tr></thead><tbody>")
    for source in data["sources"]:
        parts.append(
            f"<tr><td>{_esc(source['version'])}</td><td>{_esc(source['file'])}</td>"
            f"<td>{source['bytes']:,}</td><td><code>{_esc(source['sha256'])}</code></td></tr>"
        )
    parts.append("</tbody></table>")
    parts.append(
        f'<p class="lead">量表文件 {_esc(data["rubric"]["file"])} · '
        f'{data["rubric"]["bytes"]:,} 字节 · SHA-256 {_esc(data["rubric"]["sha256"])}。'
        "本页无脚本、无外部资源、无网络请求；完整候选只来自仓库内已保存的合成开发报告。</p>"
    )
    parts.append("</main></body></html>")
    return "\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--data", type=Path)
    args = parser.parse_args(argv)
    data = build_data()
    page = render_html(data)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    encoded = page.encode("utf-8")
    with args.output.open("xb") as handle:
        handle.write(encoded)
    result = {
        "status": "written",
        "output": str(args.output),
        "bytes": len(encoded),
        "sha256": _sha256(encoded),
        "entries": len(data["entries"]),
        "manual_review_completed": False,
    }
    if args.data is not None:
        args.data.parent.mkdir(parents=True, exist_ok=True)
        data_bytes = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        with args.data.open("xb") as handle:
            handle.write(data_bytes)
        result["data_output"] = str(args.data)
        result["data_bytes"] = len(data_bytes)
        result["data_sha256"] = _sha256(data_bytes)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
