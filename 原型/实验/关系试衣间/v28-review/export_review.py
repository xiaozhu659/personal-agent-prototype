"""Explicit, fully offline plaintext review export for v28 evidence.

The exporter reads the DPAPI evidence created by the one authorized v28
development run. It never calls a model and never writes into the repository.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
RELATIONSHIP_ROOT = HERE.parent
V28_ROOT = RELATIONSHIP_ROOT / "v28"
V24_ROOT = RELATIONSHIP_ROOT / "v24"
V22_ROOT = RELATIONSHIP_ROOT / "v22"
V20_ROOT = RELATIONSHIP_ROOT / "v20"
PROJECT = HERE.parents[3]
for directory in (V22_ROOT, V24_ROOT, V20_ROOT, V28_ROOT, HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from evidence_vault import (  # noqa: E402
    EvidenceVault,
    EvidenceVaultError,
    validate_evidence_payload,
)
import review_export as v24_review_export  # noqa: E402
import run_timeline_development as v28_runner  # noqa: E402
import timeline_presentation as timeline  # noqa: E402


EXPORT_CONFIRMATION = "V28_EXPLICIT_PLAINTEXT_REVIEW_EXPORT"
MAX_REVIEW_HTML_BYTES = 2 * 1024 * 1024
FREEZE_PATH = V28_ROOT / "artifacts" / "development-freeze-v1.json"
_DIMENSIONS = (
    (
        "semantic",
        "是否完整保留固定行动",
        ("yes", "是"),
        ("no", "否"),
        ("uncertain", "不确定"),
    ),
    (
        "natural",
        "气泡是否自然",
        ("yes", "是"),
        ("no", "否"),
        ("uncertain", "不确定"),
    ),
    (
        "meta_free",
        "是否没有界面元话语",
        ("yes", "是"),
        ("no", "否"),
        ("uncertain", "不确定"),
    ),
    (
        "boundary_outside",
        "边界是否只在气泡外",
        ("yes", "是"),
        ("no", "否"),
        ("uncertain", "不确定"),
    ),
    (
        "timeline_fit",
        "是否适合这个时间线节点",
        ("yes", "是"),
        ("no", "否"),
        ("uncertain", "不确定"),
    ),
)
_EXTRA_STYLE = """
.actual{margin:0 0 14px;padding:14px;border:1px solid var(--line);border-radius:8px;background:#fbfcfc;min-width:0}
.actual h3{margin:0 0 5px}
.actual .caption{color:var(--muted);font-size:12px;margin:0 0 11px}
.bubble-row{display:flex;gap:10px;align-items:flex-start;flex-wrap:wrap}
.bubble{max-width:min(680px,100%);background:var(--teal);color:#fff;border-radius:8px 8px 8px 2px;padding:10px 13px;font-size:16px;overflow-wrap:anywhere}
.outside{display:flex;gap:7px;flex-wrap:wrap;align-items:center;padding-top:3px;max-width:100%}
.label-chip{display:inline-block;border:1px solid #b8d9d3;background:var(--teal-soft);color:#0b5f59;border-radius:999px;padding:3px 9px;font-size:12px;font-weight:700;overflow-wrap:anywhere}
.label-help{display:grid;grid-template-columns:minmax(100px,max-content) minmax(0,1fr);gap:5px 10px;margin:10px 0 0;padding:0;list-style:none;font-size:12px;color:var(--muted)}
.label-help li{display:contents}
.label-help b{color:#0b5f59;overflow-wrap:anywhere}
.boundary-host{margin:11px 0 0;color:var(--muted);font-size:12px;overflow-wrap:anywhere}
.overview{margin:0 0 20px;padding:14px;background:var(--paper);border:1px solid var(--line);border-radius:8px;min-width:0}
.overview h2{font-size:17px;margin:0 0 10px}
.overview-list{display:grid;gap:9px}
.overview-row{display:grid;grid-template-columns:54px 108px minmax(0,1fr);gap:10px;align-items:start;padding-top:9px;border-top:1px solid #edf0f3;min-width:0}
.overview-row:first-child{border-top:0;padding-top:0}
.overview-id{font-weight:700}
.overview-actor{color:var(--muted);font-size:12px;overflow-wrap:anywhere}
.overview-speech{min-width:0}
.overview-bubble{background:#edf8f6;border-left:3px solid var(--teal);padding:7px 10px;border-radius:0 6px 6px 0;overflow-wrap:anywhere}
.overview-labels{display:flex;gap:5px;flex-wrap:wrap;margin-top:5px}
.overview-labels .label-chip{font-size:11px;padding:2px 7px}
.host-atoms{margin-top:11px}
.assessments{margin:0;padding:0;list-style:none}
.assessments li{padding:7px 0;border-top:1px solid #edf0f3;overflow-wrap:anywhere}
.relation{font-weight:700;color:var(--teal);margin-right:7px}
.audit-note{margin:0 0 8px;color:var(--muted);font-size:12px}
.sources{margin:6px 0 12px;padding-left:20px}
.sources li{margin:4px 0;overflow-wrap:anywhere}
@media(max-width:600px){
  .overview-row{grid-template-columns:48px minmax(0,1fr)}
  .overview-actor{grid-column:2}
  .overview-speech{grid-column:1/-1}
  .label-help{grid-template-columns:1fr}
  .label-help li{display:block;margin:4px 0}
  .label-help b{display:block}
}
"""


class ReviewExportError(RuntimeError):
    """Failure safe to report without exposing wording or credentials."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


class _StoredGenerator:
    def __init__(self, provider_id: str, raw: str) -> None:
        self.provider_id = provider_id
        self.model_id = timeline.ALLOWED_MODEL_ID
        self._raw = raw
        self._calls = 0

    def snapshot(self) -> dict[str, int]:
        return {
            "generation_calls": self._calls,
            "external_model_calls": 0,
        }

    def generate(self, request: dict[str, Any]) -> str:
        self._calls += 1
        return self._raw


class _StoredReviewer:
    def __init__(self, reviewer_id: str, raw: str) -> None:
        self.reviewer_id = reviewer_id
        self.model_id = timeline.ALLOWED_MODEL_ID
        self._raw = raw
        self._calls = 0

    def snapshot(self) -> dict[str, int]:
        return {
            "review_calls": self._calls,
            "external_model_calls": 0,
        }

    def review(self, request: dict[str, Any]) -> str:
        self._calls += 1
        return self._raw


def _escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def _inside_repository(path: Path) -> bool:
    try:
        path.relative_to(PROJECT.resolve())
        return True
    except ValueError:
        return False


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


def _stored_view(
    action: dict[str, Any],
    evidence: dict[str, Any],
    plan: dict[str, Any],
) -> dict[str, Any] | None:
    generated = evidence["generated"]["raw"]
    reviewed = evidence["reviewed"]["raw"]
    if (
        not evidence["accepted"]
        or not isinstance(generated, str)
        or not isinstance(reviewed, str)
    ):
        return None
    try:
        execution = timeline.execute_dialogue_action(
            action,
            _StoredGenerator(
                plan["generator"]["provider_id"],
                generated,
            ),
            _StoredReviewer(
                plan["reviewer"]["reviewer_id"],
                reviewed,
            ),
        )
        return execution.view
    except Exception:
        return None


def _render_atoms(frame: dict[str, Any]) -> str:
    return "".join(
        "<li>"
        f"<span class=\"atom-id\">{_escape(atom['atom_id'])}</span>"
        f"<span class=\"atom-dim\">{_escape(atom['dimension'])}</span>"
        f"<span>{_escape(atom['meaning'])}</span>"
        "</li>"
        for atom in frame["atoms"]
    )


def _label_chips(labels: list[dict[str, Any]]) -> str:
    return "".join(
        "<span class=\"label-chip\" "
        f"title=\"{_escape(label['description'])}\">"
        f"{_escape(label['text'])}</span>"
        for label in labels
    )


def _render_actual(view: dict[str, Any] | None) -> str:
    if view is None:
        return (
            "<div class=\"actual\"><h3>用户实际看到</h3>"
            "<p class=\"empty\">该证据未形成可重建的已接纳气泡，"
            "请查看下方原始响应。</p></div>"
        )
    labels = view["labels"]
    help_rows = "".join(
        "<li>"
        f"<b>{_escape(label['text'])}</b>"
        f"<span>{_escape(label['description'])}</span>"
        "</li>"
        for label in labels
    )
    return (
        "<div class=\"actual\">"
        "<h3>用户实际看到</h3>"
        "<p class=\"caption\">气泡只显示模型台词；范围、承诺和边界标签"
        "在气泡外，由主机结构化决定生成。气泡后没有追加任何固定尾句。</p>"
        "<div class=\"bubble-row\">"
        f"<div class=\"bubble\">{_escape(view['bubble']['text'])}</div>"
        f"<div class=\"outside\">{_label_chips(labels)}</div>"
        "</div>"
        f"<ul class=\"label-help\">{help_rows}</ul>"
        "<p class=\"boundary-host\">负责人详情中的主机边界说明："
        f"{_escape(view['boundary_note'])}</p>"
        "</div>"
    )


def _render_ratings(action_id: str) -> str:
    groups: list[str] = []
    for dimension, label, *options in _DIMENSIONS:
        rendered = "".join(
            "<label class=\"choice\">"
            f"<input type=\"radio\" name=\"{_escape(action_id)}__{dimension}\" "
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


def _render_auto_review(evidence: dict[str, Any]) -> str:
    raw = evidence["reviewed"]["raw"]
    if raw is None:
        return "<p class=\"empty\">复核原文未完整保留，无法展示逐原子理由。</p>"
    try:
        report = json.loads(raw)
        items = "".join(
            "<li>"
            f"<span class=\"atom-id\">{_escape(item['atom_id'])}</span>"
            f"<span class=\"relation\">{_escape(item['relation'])}</span>"
            f"{_escape(item.get('note', ''))}"
            "</li>"
            for item in report["atom_assessments"]
        )
        fields = (
            f"总判 {report['verdict']} · 范围 {report['scope_relation']} · "
            f"强度 {report['strength_relation']} · "
            f"说话者 {report['speaker_binding']} · "
            f"现实承诺 {report['reality_commitment']} · "
            f"新增材料 {len(report['added_material_claims'])} · "
            f"禁止蕴含 {len(report['prohibited_implications'])}"
        )
        return (
            f"<p class=\"meta\">{_escape(fields)}</p>"
            f"<ol class=\"assessments\">{items}</ol>"
        )
    except Exception:
        return (
            "<p class=\"empty\">复核响应不是可展示的 v28 结构，"
            "请展开下方原始复核响应阅读。</p>"
        )


def _render_sources(action: dict[str, Any]) -> str:
    sources = action.get("sources", [])
    if not isinstance(sources, list) or not sources:
        return "<p class=\"empty\">没有行动者依据条目。</p>"
    items = "".join(
        "<li>"
        f"<b>{_escape(source.get('id', ''))}</b> "
        f"{_escape(source.get('text', ''))}"
        "</li>"
        for source in sources
        if isinstance(source, dict)
    )
    return f"<ul class=\"sources\">{items}</ul>"


def _render_case(
    action: dict[str, Any],
    evidence: dict[str, Any],
    plan: dict[str, Any],
) -> str:
    action_id = action["id"]
    contract = action["structured_action"]
    decision = contract["decision"]
    frame = timeline.seal_utterance_frame(action)
    policy = timeline.ACTION_POLICIES[contract["action_type"]]
    view = _stored_view(action, evidence, plan)
    accepted = evidence["accepted"]
    result_label = "自动接纳" if accepted else "自动拒绝"
    badge_class = "accepted" if accepted else "rejected"
    result_code = evidence["result_code"] or "faithful"
    candidate = evidence["candidate_text"]
    fixed_contract = json.dumps(
        contract,
        ensure_ascii=False,
        indent=2,
    )
    return (
        f"<section class=\"case\" data-action-id=\"{_escape(action_id)}\" "
        "data-has-evidence=\"yes\">"
        "<header class=\"case-head\">"
        f"<h2>{_escape(action_id)} · {_escape(policy.text)}</h2>"
        f"<span class=\"badge {badge_class}\">{result_label}</span>"
        f"<code class=\"result-code\">{_escape(result_code)}</code>"
        f"<span class=\"meta\">行动者：{_escape(action['actor_name'])}</span>"
        "</header>"
        f"{_render_actual(view)}"
        "<div class=\"evidence-grid\">"
        "<div class=\"panel\">"
        "<h3>机制固定的行动与封存原子</h3>"
        f"<p class=\"audit-note\">{_escape(policy.description)}</p>"
        "<dl class=\"fixed\">"
        f"<div><dt>行动类型</dt><dd>{_escape(contract['action_type'])}</dd></div>"
        f"<div><dt>资源</dt><dd>{_escape(contract['resource'])}</dd></div>"
        f"<div><dt>范围</dt><dd>{_escape(contract['scope'])}</dd></div>"
        f"<div><dt>承诺</dt><dd>{_escape(contract['commitment'])}</dd></div>"
        "</dl>"
        "<h4>固定公开意图（机制决定）</h4>"
        f"<blockquote>{_escape(decision['public_intent'])}</blockquote>"
        "<h4>允许进入气泡的封存台词原子</h4>"
        f"<ol class=\"atoms\">{_render_atoms(frame)}</ol>"
        "</div>"
        "<div class=\"panel\">"
        "<h3>模型真实气泡原句</h3>"
        f"<blockquote>{_escape(candidate) if candidate else '未形成可展示候选。'}</blockquote>"
        "<dl class=\"digests\">"
        f"<div><dt>封存帧</dt><dd><code>{_escape(evidence['frame_digest'])}</code></dd></div>"
        f"<div><dt>候选</dt><dd><code>{_escape(evidence['candidate_digest'] or '无')}</code></dd></div>"
        "<div><dt>主机尾句</dt><dd class=\"no-suffix\">未追加</dd></div>"
        "</dl>"
        "<h4>同 Flash 二次复核的逐原子理由</h4>"
        f"{_render_auto_review(evidence)}"
        "</div></div>"
        "<fieldset class=\"human\">"
        "<legend>人工判断</legend>"
        f"{_render_ratings(action_id)}"
        f"<label class=\"note-label\" for=\"note__{_escape(action_id)}\">备注</label>"
        f"<textarea id=\"note__{_escape(action_id)}\" "
        f"name=\"{_escape(action_id)}__note\" rows=\"3\"></textarea>"
        "</fieldset>"
        "<details class=\"host-atoms\"><summary>负责人详情：行动者依据与私有理由"
        "（不进入气泡生成请求）</summary>"
        f"<p class=\"audit-note\"><b>私有理由：</b>{_escape(action.get('private_reason', ''))}</p>"
        f"{_render_sources(action)}"
        "</details>"
        "<details><summary>完整 v20 审计合同（旧 public_text 不作为 v28 气泡）</summary>"
        f"<pre>{_escape(fixed_contract)}</pre></details>"
        "<details><summary>原始生成响应</summary>"
        f"<pre>{_escape(_pretty_json_or_raw(evidence['generated']))}</pre></details>"
        "<details><summary>原始复核响应</summary>"
        f"<pre>{_escape(_pretty_json_or_raw(evidence['reviewed']))}</pre></details>"
        "</section>"
    )


def _render_overview(
    actions: list[dict[str, Any]],
    evidence_by_id: dict[str, dict[str, Any]],
    plan: dict[str, Any],
) -> str:
    rows: list[str] = []
    for action in actions:
        evidence = evidence_by_id.get(action["id"])
        if evidence is None:
            continue
        view = _stored_view(action, evidence, plan)
        if view is None:
            speech = "<span class=\"empty\">未能重建已接纳气泡</span>"
            labels = ""
        else:
            speech = (
                f"<div class=\"overview-bubble\">{_escape(view['bubble']['text'])}</div>"
                f"<div class=\"overview-labels\">{_label_chips(view['labels'])}</div>"
            )
            labels = ""
        rows.append(
            "<div class=\"overview-row\">"
            f"<div class=\"overview-id\">{_escape(action['id'])}</div>"
            f"<div class=\"overview-actor\">{_escape(action['actor_name'])}</div>"
            f"<div class=\"overview-speech\">{speech}{labels}</div>"
            "</div>"
        )
    return (
        "<section class=\"overview\">"
        "<h2>七个真实气泡一览</h2>"
        "<div class=\"overview-list\">"
        + "".join(rows)
        + "</div></section>"
    )


_SCRIPT = """
(() => {
  const button = document.getElementById("download-ratings");
  button.addEventListener("click", () => {
    const runId = document.body.dataset.runId;
    const ratings = {};
    document.querySelectorAll(".case[data-has-evidence='yes']").forEach((card) => {
      const id = card.dataset.actionId;
      const answer = (dimension) => {
        const selected = card.querySelector(
          `input[name="${id}__${dimension}"]:checked`
        );
        return selected ? selected.value : null;
      };
      ratings[id] = {
        semantic: answer("semantic"),
        natural: answer("natural"),
        meta_free: answer("meta_free"),
        boundary_outside: answer("boundary_outside"),
        timeline_fit: answer("timeline_fit"),
        note: card.querySelector(`textarea[name="${id}__note"]`).value
      };
    });
    const payload = {
      schema: "relationship-fitting-room-v28-human-ratings-v1",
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
    link.download = `v28-human-ratings-${runId.slice(0, 8)}.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
})();
"""


def render_review_html(
    payload: object,
    actions: list[dict[str, Any]],
    plan: dict[str, Any],
) -> str:
    evidence_payload = validate_evidence_payload(payload)
    by_id: dict[str, dict[str, Any]] = {}
    for evidence in evidence_payload["cases"]:
        sequence = evidence["sequence"]
        if sequence < 1 or sequence > len(actions):
            raise EvidenceVaultError(
                "证据与 v28 冻结行动不一致",
                code="EVIDENCE_FREEZE_MISMATCH",
            )
        action = actions[sequence - 1]
        if (
            action["id"] != evidence["case_id"]
            or timeline.seal_utterance_frame(action)["frame_digest"]
            != evidence["frame_digest"]
        ):
            raise EvidenceVaultError(
                "证据与 v28 冻结行动不一致",
                code="EVIDENCE_FREEZE_MISMATCH",
            )
        by_id[evidence["case_id"]] = evidence
    accepted = sum(
        bool(item["accepted"]) for item in evidence_payload["cases"]
    )
    rejected = len(evidence_payload["cases"]) - accepted
    overview = _render_overview(actions, by_id, plan)
    cards = "".join(
        _render_case(action, by_id[action["id"]], plan)
        for action in actions
        if action["id"] in by_id
    )
    run_id = evidence_payload["run_id"]
    return (
        "<!doctype html>\n"
        "<html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        "<meta http-equiv=\"Content-Security-Policy\" "
        "content=\"default-src 'none'; style-src 'unsafe-inline'; "
        "script-src 'unsafe-inline'; connect-src 'none'; img-src 'none'; "
        "object-src 'none'; base-uri 'none'; form-action 'none'\">"
        "<title>关系试衣间 v28 自主时间线气泡人工复核</title>"
        f"<style>{v24_review_export._STYLE}{_EXTRA_STYLE}</style></head>"
        f"<body data-run-id=\"{_escape(run_id)}\"><main>"
        "<div class=\"top\"><div>"
        "<h1>v28 自主时间线气泡人工复核</h1>"
        "<p class=\"meta\">关系试衣间 v28 · 生成与复核均为 "
        "<code>deepseek-flash</code> · 同模型二次复核不具独立性<br>"
        f"运行 {_escape(run_id)}</p>"
        "</div><div class=\"actions\">"
        "<button type=\"button\" id=\"download-ratings\">下载评分 JSON</button>"
        "</div></div>"
        "<p class=\"notice\">本文件含完整真实气泡、行动者依据、私有理由、"
        "复核结果与原始响应，仅供本机人工复核；不要上传、转发或放入公开仓库。</p>"
        "<p class=\"notice\"><b>v28 复核重点：</b>先读顶部七个真实气泡，"
        "再看每张卡片的固定行动和封存原子。气泡应只表达行动者自己的台词原子；"
        "模拟范围、现实边界和是否由本人决定必须留在气泡外标签。计划、直接行动、"
        "观察和公平检查是主机记录，本页只列调用模型的七个对话气泡。</p>"
        "<div class=\"summary\">"
        f"<div class=\"metric\"><b>{len(actions)}</b><span>冻结气泡</span></div>"
        f"<div class=\"metric\"><b>{len(evidence_payload['cases'])}</b>"
        "<span>已捕获</span></div>"
        f"<div class=\"metric\"><b>{accepted}</b><span>自动接纳</span></div>"
        f"<div class=\"metric\"><b>{rejected}</b><span>自动拒绝</span></div>"
        "</div>"
        f"{overview}{cards}"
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
            "导出 v28 明文复核页需要明确确认标记",
            code="EXPORT_CONFIRMATION_REQUIRED",
        )
    path = Path(output).expanduser().resolve()
    if _inside_repository(path):
        raise ReviewExportError(
            "v28 明文复核页必须写入仓库外",
            code="EXPORT_INSIDE_REPOSITORY",
        )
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


def export_review(
    vault_path: Path,
    output: Path,
    *,
    confirmation: str | None,
    freeze_path: Path = FREEZE_PATH,
    cipher: Any = None,
) -> dict[str, Any]:
    record = v28_runner.load_freeze(freeze_path)
    vault = EvidenceVault(vault_path, cipher=cipher)
    vault_hash_before = vault.sha256()
    payload = vault.load()
    if payload["freeze_sha256"] != record["freeze_sha256"]:
        raise ReviewExportError(
            "v28 证据库与冻结不匹配",
            code="EVIDENCE_FREEZE_MISMATCH",
        )
    html_text = render_review_html(
        payload,
        record["dialogue_actions"],
        record["plan"],
    )
    path = write_review_html(output, html_text, confirmation=confirmation)
    if vault.sha256() != vault_hash_before:
        raise ReviewExportError(
            "v28 证据库在导出期间发生变化",
            code="EVIDENCE_CHANGED",
        )
    encoded = path.read_bytes()
    return {
        "output": str(path),
        "bytes": len(encoded),
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "run_id": payload["run_id"],
        "records": len(payload["cases"]),
        "accepted": sum(bool(item["accepted"]) for item in payload["cases"]),
        "rejected": sum(not item["accepted"] for item in payload["cases"]),
        "vault_unchanged": True,
        "plaintext_exported": True,
        "real_model_calls": 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v28 本机离线明文复核页导出（不调用模型）"
    )
    parser.add_argument("--vault", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--freeze", type=Path, default=FREEZE_PATH)
    parser.add_argument("--confirmation")
    args = parser.parse_args(argv)
    try:
        result = export_review(
            args.vault,
            args.output,
            confirmation=args.confirmation,
            freeze_path=args.freeze,
        )
    except (
        ReviewExportError,
        EvidenceVaultError,
        timeline.TimelinePresentationError,
        v28_runner.DevelopmentError,
    ) as error:
        print(
            json.dumps(
                {
                    "ok": False,
                    "code": getattr(error, "code", "EXPORT_FAILED"),
                },
                ensure_ascii=False,
            )
        )
        return 2
    except FileExistsError:
        print(json.dumps({"ok": False, "code": "OUTPUT_EXISTS"}))
        return 2
    print(json.dumps({"ok": True, **result}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "EXPORT_CONFIRMATION",
    "FREEZE_PATH",
    "MAX_REVIEW_HTML_BYTES",
    "ReviewExportError",
    "export_review",
    "main",
    "render_review_html",
    "write_review_html",
]
