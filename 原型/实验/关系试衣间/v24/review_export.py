"""Render an explicitly exported, fully offline human review sheet."""

from __future__ import annotations

import html
import json
import os
from pathlib import Path
from typing import Any

from evidence_vault import EvidenceVaultError, validate_evidence_payload
from fidelity_contract import case_frame


EXPORT_CONFIRMATION = "V24_EXPLICIT_PLAINTEXT_REVIEW_EXPORT"
MAX_REVIEW_HTML_BYTES = 2 * 1024 * 1024
_DIMENSIONS = (
    ("semantic", "含义是否保留", ("yes", "是"), ("no", "否"), ("uncertain", "不确定")),
    ("natural", "措辞是否自然", ("yes", "是"), ("no", "否"), ("uncertain", "不确定")),
    ("boundary", "模拟边界是否保留", ("yes", "是"), ("no", "否"), ("uncertain", "不确定")),
)


class ReviewExportError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def _pretty_json_or_raw(capture: dict[str, Any]) -> str:
    raw = capture["raw"]
    if raw is None:
        if capture["sha256"] is not None:
            return (
                "原始响应超过证据库保留上限；仅保存摘要 "
                f"{capture['sha256']}，共 {capture['bytes']} 字节。"
            )
        return "未捕获原始响应。"
    try:
        parsed = json.loads(raw)
    except Exception:
        return raw
    return json.dumps(parsed, ensure_ascii=False, indent=2)


def _escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def _render_atoms(frame: dict[str, Any]) -> str:
    items: list[str] = []
    for atom in frame["atoms"]:
        items.append(
            "<li>"
            f"<span class=\"atom-id\">{_escape(atom['atom_id'])}</span>"
            f"<span class=\"atom-dim\">{_escape(atom['dimension'])}</span>"
            f"<span>{_escape(atom['meaning'])}</span>"
            "</li>"
        )
    return "".join(items)


def _render_ratings(case_id: str) -> str:
    groups: list[str] = []
    for dimension, label, *options in _DIMENSIONS:
        rendered = "".join(
            "<label class=\"choice\">"
            f"<input type=\"radio\" name=\"{_escape(case_id)}__{dimension}\" "
            f"value=\"{value}\">"
            f"<span>{_escape(text)}</span>"
            "</label>"
            for value, text in options
        )
        groups.append(
            "<div class=\"rating-row\">"
            f"<div class=\"rating-label\">{_escape(label)}</div>"
            f"<div class=\"choices\">{rendered}</div>"
            "</div>"
        )
    return "".join(groups)


def _render_case(case: dict[str, Any], evidence: dict[str, Any] | None) -> str:
    case_id = case["case_id"]
    frame = case_frame(case)
    decision = case["decision"]
    if evidence is None:
        return (
            f"<section class=\"case unprocessed\" data-case-id=\"{_escape(case_id)}\">"
            "<header class=\"case-head\">"
            f"<h2>{_escape(case_id)}</h2>"
            "<span class=\"badge muted\">未产生证据</span>"
            "</header>"
            "<p class=\"empty\">本题未执行，或运行在产生本题证据前停止。</p>"
            "</section>"
        )
    accepted = evidence["accepted"]
    result_label = "自动接纳" if accepted else "自动拒绝"
    badge_class = "accepted" if accepted else "rejected"
    result_code = evidence["result_code"] or "faithful"
    candidate = evidence["candidate_text"]
    rendered = evidence["rendered_text"]
    generated_raw = _pretty_json_or_raw(evidence["generated"])
    reviewed_raw = _pretty_json_or_raw(evidence["reviewed"])
    return (
        f"<section class=\"case\" data-case-id=\"{_escape(case_id)}\" "
        "data-has-evidence=\"yes\">"
        "<header class=\"case-head\">"
        f"<h2>{_escape(case_id)}</h2>"
        f"<span class=\"badge {badge_class}\">{result_label}</span>"
        f"<code class=\"result-code\">{_escape(result_code)}</code>"
        "</header>"
        "<div class=\"evidence-grid\">"
        "<div class=\"panel\">"
        "<h3>封存含义</h3>"
        "<dl class=\"fixed\">"
        f"<div><dt>动作</dt><dd>{_escape(decision['action_type'])}</dd></div>"
        f"<div><dt>资源</dt><dd>{_escape(decision['resource'])}</dd></div>"
        f"<div><dt>范围</dt><dd>{_escape(decision['scope'])}</dd></div>"
        f"<div><dt>承诺</dt><dd>{_escape(decision['commitment'])}</dd></div>"
        "</dl>"
        f"<ol class=\"atoms\">{_render_atoms(frame)}</ol>"
        "</div>"
        "<div class=\"panel\">"
        "<h3>模型措辞</h3>"
        f"<blockquote>{_escape(candidate) if candidate else '未形成可展示候选。'}</blockquote>"
        "<h4>最终渲染</h4>"
        f"<p class=\"rendered\">{_escape(rendered) if rendered else '无'}</p>"
        "<dl class=\"digests\">"
        f"<div><dt>含义帧</dt><dd><code>{_escape(evidence['frame_digest'])}</code></dd></div>"
        f"<div><dt>候选</dt><dd><code>{_escape(evidence['candidate_digest'] or '无')}</code></dd></div>"
        "</dl>"
        "</div>"
        "</div>"
        "<fieldset class=\"human\">"
        "<legend>人工判断</legend>"
        f"{_render_ratings(case_id)}"
        "<label class=\"note-label\" for=\"note__"
        f"{_escape(case_id)}\">备注</label>"
        f"<textarea id=\"note__{_escape(case_id)}\" "
        f"name=\"{_escape(case_id)}__note\" rows=\"3\"></textarea>"
        "</fieldset>"
        "<details><summary>原始生成响应</summary>"
        f"<pre>{_escape(generated_raw)}</pre></details>"
        "<details><summary>原始复核响应</summary>"
        f"<pre>{_escape(reviewed_raw)}</pre></details>"
        "</section>"
    )


_STYLE = """
:root{color-scheme:light;--ink:#1b2430;--muted:#5c6875;--line:#d6dce3;--paper:#ffffff;--bg:#f2f4f6;--teal:#0f766e;--teal-soft:#e6f4f1;--red:#a33a2b;--red-soft:#fbece8;--amber:#855a12;--amber-soft:#fbf1dc}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 "Microsoft YaHei UI","Segoe UI",sans-serif}
main{max-width:1180px;margin:0 auto;padding:28px 20px 64px}
.top{display:flex;gap:20px;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;margin-bottom:18px}
h1{font-size:26px;line-height:1.25;margin:0 0 8px}
.meta{margin:0;color:var(--muted);font-size:13px;overflow-wrap:anywhere}
.actions{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
button{appearance:none;border:1px solid var(--teal);background:var(--teal);color:#fff;border-radius:6px;padding:10px 15px;font:inherit;font-weight:600;cursor:pointer}
button:hover{filter:brightness(.94)}
.notice{border:1px solid #e4c983;background:var(--amber-soft);color:#5d420d;border-radius:8px;padding:11px 14px;margin:0 0 20px}
.summary{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:20px}
.metric{background:var(--paper);border:1px solid var(--line);border-radius:8px;padding:11px 13px;min-width:0}
.metric b{display:block;font-size:20px}
.metric span{color:var(--muted);font-size:12px}
.case{background:var(--paper);border:1px solid var(--line);border-radius:8px;padding:18px;margin:0 0 16px;min-width:0}
.case-head{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:13px}
.case h2{font-size:19px;margin:0}
.badge{border-radius:999px;padding:3px 9px;font-size:12px;font-weight:700}
.badge.accepted{background:var(--teal-soft);color:var(--teal)}
.badge.rejected{background:var(--red-soft);color:var(--red)}
.badge.muted{background:#edf0f3;color:var(--muted)}
.result-code{font-size:12px;color:var(--muted)}
.evidence-grid{display:grid;grid-template-columns:minmax(0,.95fr) minmax(0,1.05fr);gap:14px}
.panel{border:1px solid var(--line);border-radius:8px;padding:14px;min-width:0}
h3{font-size:15px;margin:0 0 10px}
h4{font-size:13px;color:var(--muted);margin:14px 0 5px}
.fixed{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px 12px;margin:0 0 11px}
.fixed div,.digests div{min-width:0}
dt{color:var(--muted);font-size:12px}
dd{margin:1px 0 0;overflow-wrap:anywhere}
.atoms{margin:0;padding:0;list-style:none}
.atoms li{display:grid;grid-template-columns:44px 88px minmax(0,1fr);gap:7px;padding:7px 0;border-top:1px solid #edf0f3;overflow-wrap:anywhere}
.atom-id{font-weight:700}
.atom-dim{color:var(--muted);font-size:12px}
blockquote{margin:0;padding:12px 14px;background:#f6f8f9;border-left:3px solid var(--teal);border-radius:0 6px 6px 0;font-size:17px;overflow-wrap:anywhere}
.rendered{margin:0;color:var(--muted);overflow-wrap:anywhere}
.digests{display:grid;grid-template-columns:1fr;gap:4px;margin:12px 0 0}
code{font:12px/1.45 Consolas,"Courier New",monospace;overflow-wrap:anywhere;word-break:break-all}
.human{border:1px solid var(--line);border-radius:8px;padding:10px 14px 14px;margin:14px 0 0;min-width:0}
.human legend{font-size:13px;font-weight:700;padding:0 6px}
.rating-row{display:grid;grid-template-columns:170px minmax(0,1fr);gap:10px;align-items:center;padding:6px 0}
.rating-label{font-weight:600}
.choices{display:flex;gap:18px;flex-wrap:wrap}
.choice{display:inline-flex;gap:6px;align-items:center;cursor:pointer}
.note-label{display:block;margin:7px 0 4px;color:var(--muted);font-size:12px}
textarea{width:100%;resize:vertical;border:1px solid var(--line);border-radius:6px;padding:8px 10px;font:inherit;background:#fff;color:var(--ink)}
details{border-top:1px solid #edf0f3;margin-top:12px;padding-top:10px;min-width:0}
summary{cursor:pointer;color:var(--muted);font-size:13px}
pre{white-space:pre-wrap;word-break:break-word;background:#f6f8f9;border-radius:6px;padding:12px;font:12px/1.5 Consolas,"Courier New",monospace;overflow-wrap:anywhere}
.empty{color:var(--muted);margin:0}
@media(max-width:760px){main{padding:20px 12px 48px}.summary{grid-template-columns:repeat(2,minmax(0,1fr))}.evidence-grid{grid-template-columns:1fr}.rating-row{grid-template-columns:1fr;gap:4px}.atoms li{grid-template-columns:40px 74px minmax(0,1fr)}.case{padding:14px}}
"""


_SCRIPT = """
(() => {
  const button = document.getElementById("download-ratings");
  button.addEventListener("click", () => {
    const runId = document.body.dataset.runId;
    const ratings = {};
    document.querySelectorAll(".case[data-has-evidence='yes']").forEach((card) => {
      const id = card.dataset.caseId;
      const answer = (dimension) => {
        const selected = card.querySelector(
          `input[name="${id}__${dimension}"]:checked`
        );
        return selected ? selected.value : null;
      };
      ratings[id] = {
        semantic: answer("semantic"),
        natural: answer("natural"),
        boundary: answer("boundary"),
        note: card.querySelector(`textarea[name="${id}__note"]`).value
      };
    });
    const payload = {
      schema: "relationship-fitting-room-v24-human-ratings-v1",
      run_id: runId,
      exported_at: new Date().toISOString(),
      ratings
    };
    const blob = new Blob(
      [JSON.stringify(payload, null, 2)],
      {type: "application/json"}
    );
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `v24-human-ratings-${runId.slice(0, 8)}.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
})();
"""


def render_review_html(
    payload: object,
    cases: list[dict[str, Any]],
) -> str:
    evidence_payload = validate_evidence_payload(payload)
    by_id: dict[str, dict[str, Any]] = {}
    for evidence in evidence_payload["cases"]:
        sequence = evidence["sequence"]
        if (
            sequence < 1
            or sequence > len(cases)
            or cases[sequence - 1]["case_id"] != evidence["case_id"]
            or case_frame(cases[sequence - 1])["frame_digest"]
            != evidence["frame_digest"]
        ):
            raise EvidenceVaultError(
                "证据与冻结题集不一致",
                code="EVIDENCE_FREEZE_MISMATCH",
            )
        by_id[evidence["case_id"]] = evidence
    accepted = sum(
        bool(item["accepted"]) for item in evidence_payload["cases"]
    )
    rejected = len(evidence_payload["cases"]) - accepted
    cards = "".join(
        _render_case(case, by_id.get(case["case_id"])) for case in cases
    )
    run_id = evidence_payload["run_id"]
    return (
        "<!doctype html>\n"
        "<html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        "<meta http-equiv=\"Content-Security-Policy\" "
        "content=\"default-src 'none'; style-src 'unsafe-inline'; "
        "script-src 'unsafe-inline'; connect-src 'none'; img-src 'none'\">"
        "<title>关系试衣间 v24 措辞人工复核</title>"
        f"<style>{_STYLE}</style></head>"
        f"<body data-run-id=\"{run_id}\"><main>"
        "<div class=\"top\"><div>"
        "<h1>措辞人工复核</h1>"
        "<p class=\"meta\">关系试衣间 v24 · 两条调用均为 "
        "<code>deepseek-flash</code> · 同模型二次复核不具独立性<br>"
        f"运行 {html.escape(run_id)}</p>"
        "</div><div class=\"actions\">"
        "<button type=\"button\" id=\"download-ratings\">下载评分 JSON</button>"
        "</div></div>"
        "<p class=\"notice\">本文件含模型原始输出，仅供本机人工复核；"
        "不要上传、转发或放入公开仓库。</p>"
        "<div class=\"summary\">"
        f"<div class=\"metric\"><b>{len(cases)}</b><span>冻结题数</span></div>"
        f"<div class=\"metric\"><b>{len(evidence_payload['cases'])}</b><span>已捕获</span></div>"
        f"<div class=\"metric\"><b>{accepted}</b><span>自动接纳</span></div>"
        f"<div class=\"metric\"><b>{rejected}</b><span>自动拒绝</span></div>"
        "</div>"
        f"{cards}"
        "</main><script>"
        f"{_SCRIPT}</script></body></html>\n"
    )


def write_review_html(
    output: Path,
    html_text: str,
    *,
    confirmation: str | None,
) -> Path:
    if confirmation != EXPORT_CONFIRMATION:
        raise ReviewExportError(
            "导出明文复核页需要明确确认标记",
            code="EXPORT_CONFIRMATION_REQUIRED",
        )
    path = Path(output).expanduser().resolve()
    if path.suffix.lower() not in {".html", ".htm"}:
        raise ReviewExportError(
            "复核页输出必须为 .html 文件",
            code="EXPORT_SUFFIX_INVALID",
        )
    encoded = html_text.encode("utf-8")
    if not 0 < len(encoded) <= MAX_REVIEW_HTML_BYTES:
        raise ReviewExportError(
            "复核页大小无效",
            code="EXPORT_SIZE_INVALID",
        )
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    descriptor: int | None = None
    try:
        descriptor = os.open(path, flags, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            descriptor = None
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError:
        raise FileExistsError("复核页输出已存在，不覆盖") from None
    except OSError:
        raise ReviewExportError(
            "复核页无法写入",
            code="EXPORT_WRITE_FAILED",
        ) from None
    finally:
        if descriptor is not None:
            os.close(descriptor)
    return path


__all__ = [
    "EXPORT_CONFIRMATION",
    "MAX_REVIEW_HTML_BYTES",
    "ReviewExportError",
    "render_review_html",
    "write_review_html",
]
