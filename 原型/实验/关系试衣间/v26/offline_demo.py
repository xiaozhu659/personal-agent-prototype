"""Render the v26 presentation contract as a self-contained offline page.

The page contains synthetic authored reference utterances only. It makes no
model or network calls and never consumes v25 evidence or credentials.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
from pathlib import Path
from typing import Any

from development_cases import (
    CATALOG_ID,
    case_set_digest,
    development_cases,
    validate_case_set,
)
from presentation_contract import (
    PRESENTATION_VIEW_SCHEMA,
    boundary_note,
    host_labels,
    presentation_detail,
    render_presentation_view,
)


HERE = Path(__file__).resolve().parent
DEFAULT_HTML = HERE / "artifacts" / "offline-presentation-demo-v1.html"
DEFAULT_REPORT = HERE / "artifacts" / "offline-presentation-rehearsal-v1.json"
REHEARSAL_SCHEMA = "relationship-fitting-room-v26-presentation-rehearsal-v1"
REAL_MODEL_CALLS = 0

_STYLE = """
:root {
  color-scheme: light;
  --ink: #1f2d2a;
  --muted: #5d6b66;
  --line: #d7dfdb;
  --paper: #f4f6f2;
  --surface: #ffffff;
  --accent: #24624f;
  --accent-soft: #e4f0ea;
  --boundary: #8b4b13;
  --boundary-soft: #faebd9;
  --speech: #eef4f8;
  --speech-line: #c8d9e4;
}

* { box-sizing: border-box; }

html { background: var(--paper); }

body {
  margin: 0;
  color: var(--ink);
  background: var(--paper);
  font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC",
    system-ui, sans-serif;
  font-size: 15px;
  line-height: 1.6;
  letter-spacing: 0;
}

main {
  width: min(100% - 32px, 1040px);
  margin: 0 auto;
  padding: 36px 0 56px;
}

.top {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 20px;
}

h1 {
  margin: 0 0 6px;
  font-size: 28px;
  line-height: 1.25;
  font-weight: 700;
}

.subtitle {
  margin: 0;
  color: var(--muted);
  max-width: 720px;
}

.status {
  display: inline-flex;
  align-items: center;
  min-height: 32px;
  padding: 4px 10px;
  border: 1px solid #b7cdc2;
  border-radius: 8px;
  color: #244e40;
  background: var(--accent-soft);
  font-size: 13px;
  white-space: nowrap;
}

.summary {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 1px;
  margin: 0 0 24px;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--line);
}

.summary div {
  min-width: 0;
  padding: 12px 14px;
  background: var(--surface);
}

.summary strong {
  display: block;
  font-size: 18px;
  line-height: 1.3;
}

.summary span {
  color: var(--muted);
  font-size: 12px;
}

.case-list {
  display: grid;
  gap: 14px;
}

.case {
  min-width: 0;
  padding: 18px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--surface);
}

.case-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px 12px;
  margin-bottom: 12px;
}

.case-id {
  color: var(--muted);
  font: 600 12px/1.4 ui-monospace, "Cascadia Mono", Consolas, monospace;
}

.speaker {
  font-size: 16px;
  font-weight: 700;
}

.dialogue {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: start;
  gap: 12px;
}

.speech {
  min-width: 0;
  padding: 12px 14px;
  border: 1px solid var(--speech-line);
  border-radius: 8px;
  background: var(--speech);
  overflow-wrap: anywhere;
}

.speech p {
  margin: 0;
}

.host-labels {
  display: flex;
  flex-wrap: wrap;
  justify-content: end;
  gap: 6px;
  max-width: 280px;
  margin: 0;
  padding: 2px 0;
  list-style: none;
}

.label {
  display: inline-flex;
  align-items: center;
  min-height: 28px;
  padding: 3px 9px;
  border: 1px solid #b7cdc2;
  border-radius: 8px;
  color: var(--accent);
  background: var(--accent-soft);
  font-size: 12px;
  line-height: 1.4;
  white-space: nowrap;
}

.label[data-role="boundary"] {
  color: var(--boundary);
  border-color: #e4c29f;
  background: var(--boundary-soft);
}

details {
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
}

summary {
  width: fit-content;
  color: var(--accent);
  cursor: pointer;
  font-weight: 700;
}

.detail-grid {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr);
  gap: 5px 14px;
  margin: 12px 0 0;
  font-size: 13px;
}

.detail-grid dt {
  color: var(--muted);
}

.detail-grid dd {
  min-width: 0;
  margin: 0;
  overflow-wrap: anywhere;
}

.atoms {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  margin-top: 14px;
}

.atoms h3 {
  margin: 0 0 6px;
  font-size: 13px;
}

.atoms ol {
  display: grid;
  gap: 6px;
  margin: 0;
  padding-left: 22px;
  font-size: 13px;
}

.atom-id {
  margin-right: 5px;
  color: var(--muted);
  font-family: ui-monospace, "Cascadia Mono", Consolas, monospace;
}

.note {
  margin: 12px 0 0;
  padding: 9px 11px;
  border-left: 3px solid var(--boundary);
  background: #fbf6ef;
  color: #5f4631;
  font-size: 13px;
}

.source-note {
  margin: 12px 0 0;
  color: var(--muted);
  font-size: 12px;
  overflow-wrap: anywhere;
}

@media (max-width: 720px) {
  main { width: min(100% - 24px, 1040px); padding-top: 24px; }
  h1 { font-size: 24px; }
  .summary { grid-template-columns: 1fr; }
  .dialogue { grid-template-columns: 1fr; }
  .host-labels { justify-content: start; max-width: none; }
  .atoms { grid-template-columns: 1fr; }
  .detail-grid { grid-template-columns: 1fr; }
  .detail-grid dd { margin-bottom: 5px; }
}
""".strip()


def _escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def _render_atoms(atoms: list[dict[str, str]]) -> str:
    rows = "".join(
        "<li><span class=\"atom-id\">"
        f"{_escape(atom['atom_id'])} · {_escape(atom['dimension'])}"
        f"</span>{_escape(atom['meaning'])}</li>"
        for atom in atoms
    )
    return f"<ol>{rows}</ol>"


def _render_case(case: dict[str, Any]) -> str:
    view = render_presentation_view(
        case,
        case["authored_sample_utterance"],
    )
    detail = presentation_detail(case)
    decision = detail["decision"]
    labels = "".join(
        "<li class=\"label\" "
        f"data-label-code=\"{_escape(label['code'])}\" "
        f"data-role=\"{_escape(label['role'])}\" "
        f"title=\"{_escape(label['description'])}\">"
        f"{_escape(label['text'])}</li>"
        for label in view["labels"]
    )
    return (
        f"<article class=\"case\" data-case-id=\"{_escape(view['case_id'])}\">"
        "<div class=\"case-head\">"
        f"<span class=\"case-id\">{_escape(view['case_id'])}</span>"
        "<span class=\"speaker\">"
        f"{_escape(view['speaker']['display_name'])}</span>"
        "</div>"
        "<div class=\"dialogue\">"
        "<div class=\"speech\" data-channel=\"utterance\">"
        f"<p>{_escape(view['bubble']['text'])}</p></div>"
        f"<ul class=\"host-labels\" data-channel=\"host-label\" "
        f"aria-label=\"主机呈现标签\">{labels}</ul>"
        "</div>"
        "<details><summary>负责人详情</summary>"
        "<dl class=\"detail-grid\">"
        f"<dt>行动</dt><dd>{_escape(decision['action_type'])}</dd>"
        f"<dt>资源</dt><dd>{_escape(decision['resource'])}</dd>"
        f"<dt>范围</dt><dd>{_escape(decision['scope'])}</dd>"
        f"<dt>承诺级别</dt><dd>{_escape(decision['commitment'])}</dd>"
        f"<dt>标签来源</dt><dd>{_escape(detail['label_source'])}</dd>"
        "<dt>是否读取模型文字选标签</dt><dd>"
        f"{_escape(str(detail['model_text_used_to_choose_labels']).lower())}"
        "</dd></dl>"
        "<div class=\"atoms\">"
        "<section><h3>台词含义原子 · 仅这些可进入人物台词</h3>"
        f"{_render_atoms(detail['utterance_atoms'])}</section>"
        "<section><h3>呈现含义原子 · 不进入生成请求</h3>"
        f"{_render_atoms(detail['presentation_atoms'])}</section>"
        "</div>"
        f"<p class=\"note\">{_escape(boundary_note(case))}</p>"
        "<p class=\"source-note\">上方气泡使用离线作者参考台词，"
        "不是真实模型输出；主机标签只由结构化决定映射。</p>"
        "</details></article>"
    )


def render_demo_html(cases: object | None = None) -> str:
    selected = (
        validate_case_set(development_cases())
        if cases is None
        else validate_case_set(cases)
    )
    digest = case_set_digest(selected)
    cards = "".join(_render_case(case) for case in selected)
    return (
        "<!doctype html>\n"
        "<html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        "<meta http-equiv=\"Content-Security-Policy\" "
        "content=\"default-src 'none'; style-src 'unsafe-inline'; "
        "script-src 'none'; connect-src 'none'; img-src 'none'; "
        "font-src 'none'; object-src 'none'; base-uri 'none'; "
        "form-action 'none'\">"
        "<title>关系试衣间 v26 · 台词与主机标签预览</title>"
        f"<style>{_STYLE}</style></head>"
        f"<body data-real-model-calls=\"{REAL_MODEL_CALLS}\" "
        f"data-case-count=\"{len(selected)}\" "
        f"data-catalog-digest=\"{_escape(digest)}\">"
        "<main><div class=\"top\"><div>"
        "<h1>台词与主机标签预览</h1>"
        "<p class=\"subtitle\">人物气泡只显示场景内台词；"
        "模拟范围和现实边界由主机依据结构化决定单独标记。</p>"
        "</div><span class=\"status\">离线合成样例 · 非真实模型输出</span>"
        "</div>"
        "<div class=\"summary\">"
        f"<div><strong>{len(selected)}</strong><span>合成呈现案例</span></div>"
        "<div><strong>2 条通道</strong><span>人物台词 / 主机标签</span></div>"
        "<div><strong>0 次</strong><span>真实模型与网络调用</span></div>"
        "</div>"
        f"<section class=\"case-list\" aria-label=\"呈现案例\">{cards}</section>"
        "</main></body></html>\n"
    )


def build_rehearsal_report(
    cases: object | None = None,
    html_text: str | None = None,
) -> dict[str, Any]:
    selected = (
        validate_case_set(development_cases())
        if cases is None
        else validate_case_set(cases)
    )
    rendered = render_demo_html(selected) if html_text is None else html_text
    encoded = rendered.encode("utf-8")
    return {
        "schema": REHEARSAL_SCHEMA,
        "catalog_id": CATALOG_ID,
        "case_count": len(selected),
        "case_ids": [case["case_id"] for case in selected],
        "case_set_digest": case_set_digest(selected),
        "presentation_view_schema": PRESENTATION_VIEW_SCHEMA,
        "demo_html_bytes": len(encoded),
        "demo_html_sha256": hashlib.sha256(encoded).hexdigest(),
        "utterance_source": "offline_authored_reference_not_model_output",
        "labels_source": "host_structured_decision_only",
        "model_text_used_to_choose_labels": False,
        "boundary_note_in_speech_bubble": False,
        "real_model_calls": REAL_MODEL_CALLS,
        "network_calls": 0,
        "external_cost_cny": "0.000000",
        "v25_freeze_modified": False,
    }


def _write_new(path: Path, content: str) -> Path:
    target = Path(path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    encoded = content.encode("utf-8")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    descriptor: int | None = None
    try:
        descriptor = os.open(target, flags, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            descriptor = None
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError:
        raise FileExistsError(f"输出已存在，不覆盖：{target}") from None
    finally:
        if descriptor is not None:
            os.close(descriptor)
    return target


def write_artifacts(
    *,
    html_path: Path = DEFAULT_HTML,
    report_path: Path = DEFAULT_REPORT,
) -> dict[str, Any]:
    cases = validate_case_set(development_cases())
    html_text = render_demo_html(cases)
    report = build_rehearsal_report(cases, html_text)
    if Path(html_path).exists() or Path(report_path).exists():
        raise FileExistsError("预览 HTML 或演练报告已存在，不覆盖")
    written_report = _write_new(
        Path(report_path),
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
    )
    try:
        written_html = _write_new(Path(html_path), html_text)
    except Exception:
        written_report.unlink(missing_ok=True)
        raise
    return {
        "html": str(written_html.resolve()),
        "report": str(written_report.resolve()),
        "html_sha256": report["demo_html_sha256"],
        "html_bytes": report["demo_html_bytes"],
        "real_model_calls": REAL_MODEL_CALLS,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="生成关系试衣间 v26 离线双层呈现预览（不调用模型）"
    )
    parser.add_argument("--html", type=Path, default=DEFAULT_HTML)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args(argv)
    try:
        result = write_artifacts(
            html_path=args.html,
            report_path=args.report,
        )
    except FileExistsError as error:
        print(
            json.dumps(
                {"ok": False, "code": "OUTPUT_EXISTS", "message": str(error)},
                ensure_ascii=False,
            )
        )
        return 2
    print(json.dumps({"ok": True, **result}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "DEFAULT_HTML",
    "DEFAULT_REPORT",
    "REAL_MODEL_CALLS",
    "REHEARSAL_SCHEMA",
    "build_rehearsal_report",
    "main",
    "render_demo_html",
    "write_artifacts",
]
