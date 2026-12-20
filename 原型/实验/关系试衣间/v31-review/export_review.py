"""Explicit, fully offline plaintext review export for v31 evidence.

The exporter reads the two DPAPI evidence vaults created by the one
authorized v31 development run. It never calls a model, never loads an API
key, and never writes plaintext into the repository.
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
V31_ROOT = RELATIONSHIP_ROOT / "v31"
V28_ROOT = RELATIONSHIP_ROOT / "v28"
V24_ROOT = RELATIONSHIP_ROOT / "v24"
V22_ROOT = RELATIONSHIP_ROOT / "v22"
PROJECT = HERE.parents[3]
for directory in (V22_ROOT, V24_ROOT, V28_ROOT, V31_ROOT, HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from evidence_vault import (  # noqa: E402
    EvidenceVault,
    EvidenceVaultError,
    validate_evidence_payload,
)
import review_export as v24_review_export  # noqa: E402
import run_multitimed_development as v31_runner  # noqa: E402


timeline = v31_runner.timeline
EXPORT_CONFIRMATION = "V31_EXPLICIT_PLAINTEXT_REVIEW_EXPORT"
RATINGS_SCHEMA = "relationship-fitting-room-v31-human-ratings-v1"
MAX_REVIEW_HTML_BYTES = 4 * 1024 * 1024
FREEZE_PATH = V31_ROOT / "artifacts" / "development-freeze-v1.json"
TRAJECTORY_LABELS = {
    "root": "默认根",
    "first_branch": "一级分支",
    "nested_branch": "二级分支",
}
TRAJECTORY_SHORT_LABELS = {
    "root": "根",
    "first_branch": "一级",
    "nested_branch": "二级",
}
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
        "是否适合它出现的全部时间线位置",
        ("yes", "是"),
        ("no", "否"),
        ("uncertain", "不确定"),
    ),
)
_EXTRA_STYLE = """
.summary.five{grid-template-columns:repeat(5,minmax(0,1fr))}
.overview{margin:0 0 20px;padding:14px;background:var(--paper);border:1px solid var(--line);border-radius:8px;min-width:0}
.overview h2{font-size:18px;margin:0 0 10px}
.overview-list{display:grid;gap:9px}
.overview-row{display:grid;grid-template-columns:64px 112px minmax(0,1fr);gap:10px;align-items:start;padding-top:9px;border-top:1px solid #edf0f3;min-width:0}
.overview-row:first-child{border-top:0;padding-top:0}
.overview-id{font-weight:700;overflow-wrap:anywhere}
.overview-id a{color:inherit;text-decoration:none}
.overview-id a:hover{text-decoration:underline}
.overview-actor{color:var(--muted);font-size:12px;overflow-wrap:anywhere}
.overview-speech{min-width:0}
.overview-bubble{background:#edf8f6;border-left:3px solid var(--teal);padding:7px 10px;border-radius:0 6px 6px 0;overflow-wrap:anywhere}
.overview-labels{display:flex;gap:5px;flex-wrap:wrap;margin-top:5px}
.overview-labels .label-chip{font-size:11px;padding:2px 7px}
.occ-list{display:flex;gap:5px;flex-wrap:wrap;margin-top:6px}
.occ-chip{border:1px solid var(--line);background:#fff;color:var(--muted);border-radius:999px;padding:2px 7px;font-size:11px;overflow-wrap:anywhere}
.timelines{display:grid;gap:14px;margin:0 0 20px}
.trajectory{background:var(--paper);border:1px solid var(--line);border-radius:8px;padding:15px;min-width:0}
.trajectory-head{display:flex;gap:9px;align-items:center;flex-wrap:wrap;margin-bottom:10px}
.trajectory-head h2{font-size:18px;margin:0}
.tl-list{list-style:none;margin:0;padding:0}
.tl-row{display:grid;grid-template-columns:minmax(150px,210px) minmax(0,1fr);gap:12px;padding:10px 0;border-top:1px solid #edf0f3;min-width:0}
.tl-row:first-child{border-top:0;padding-top:0}
.tl-time time{display:block;font-weight:700;font-size:13px}
.tl-node{display:block;color:var(--muted);font-size:12px;margin-top:2px;overflow-wrap:anywhere}
.tl-meta{font-size:12px;color:var(--muted);margin-bottom:4px;overflow-wrap:anywhere}
.tl-meta a{color:var(--teal);font-weight:700;text-decoration:none}
.tl-bubble{background:#edf8f6;border-left:3px solid var(--teal);padding:7px 10px;border-radius:0 6px 6px 0;overflow-wrap:anywhere}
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
.occurrences{margin:0 0 14px;padding:11px 13px;border:1px solid var(--line);border-radius:8px;background:#fbfcfc;min-width:0}
.occurrences b{font-size:13px}
.occurrences ul{margin:6px 0 0;padding-left:19px}
.occurrences li{margin:3px 0;overflow-wrap:anywhere;font-size:13px}
.occurrence-when{font-weight:700}
.host-atoms{margin-top:11px}
.assessments{margin:0;padding:0;list-style:none}
.assessments li{padding:7px 0;border-top:1px solid #edf0f3;overflow-wrap:anywhere}
.relation{font-weight:700;color:var(--teal);margin-right:7px}
.audit-note{margin:0 0 8px;color:var(--muted);font-size:12px}
.sources{margin:6px 0 12px;padding-left:20px}
.sources li{margin:4px 0;overflow-wrap:anywhere}
@media(max-width:760px){
  .summary.five{grid-template-columns:repeat(2,minmax(0,1fr))}
}
@media(max-width:600px){
  .overview-row{grid-template-columns:56px minmax(0,1fr)}
  .overview-actor{grid-column:2}
  .overview-speech{grid-column:1/-1}
  .label-help{grid-template-columns:1fr}
  .label-help li{display:block;margin:4px 0}
  .label-help b{display:block}
  .tl-row{grid-template-columns:1fr;gap:5px}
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


def _validate_record_shape(record: object) -> dict[str, Any]:
    if (
        not isinstance(record, dict)
        or record.get("format") != v31_runner.FREEZE_FORMAT
        or not isinstance(record.get("dialogue_cases"), list)
        or not isinstance(record.get("plan"), dict)
    ):
        raise ReviewExportError(
            "v31 冻结结构无效",
            code="FREEZE_INVALID",
        )
    body = {key: value for key, value in record.items() if key != "freeze_sha256"}
    if record.get("freeze_sha256") != timeline.canonical_sha256(body):
        raise ReviewExportError(
            "v31 冻结摘要不一致",
            code="FREEZE_TAMPERED",
        )
    return record


def _validate_batches(
    payloads: list[object],
    record: dict[str, Any],
) -> list[dict[str, Any]]:
    frozen_cases = record["dialogue_cases"]
    batch_size = record.get("evidence_batch_size")
    if (
        type(batch_size) is not int
        or batch_size < 1
        or batch_size > 8
        or not frozen_cases
    ):
        raise ReviewExportError(
            "v31 证据批次合同无效",
            code="EVIDENCE_BATCH_INVALID",
        )
    expected_batches = (
        len(frozen_cases) + batch_size - 1
    ) // batch_size
    if len(payloads) != expected_batches:
        raise ReviewExportError(
            "v31 明文导出需要全部证据批次",
            code="VAULT_COUNT_INVALID",
        )
    validated: list[dict[str, Any]] = []
    first_run_id: str | None = None
    offset = 0
    for batch_index, raw_payload in enumerate(payloads):
        payload = validate_evidence_payload(raw_payload)
        if payload["freeze_sha256"] != record["freeze_sha256"]:
            raise EvidenceVaultError(
                "v31 证据库与冻结摘要不匹配",
                code="EVIDENCE_FREEZE_MISMATCH",
            )
        if first_run_id is None:
            first_run_id = payload["run_id"]
        elif payload["run_id"] != first_run_id:
            raise EvidenceVaultError(
                "v31 两批证据运行编号不一致",
                code="EVIDENCE_BATCH_MISMATCH",
            )
        expected_count = min(
            batch_size,
            len(frozen_cases) - offset,
        )
        if len(payload["cases"]) != expected_count:
            raise EvidenceVaultError(
                "v31 证据批次数量与冻结不一致",
                code="EVIDENCE_FREEZE_MISMATCH",
            )
        for within_batch, evidence in enumerate(payload["cases"]):
            frozen = frozen_cases[offset + within_batch]
            if (
                evidence["case_id"] != frozen["case_id"]
                or evidence["sequence"] != within_batch + 1
                or evidence["frame_digest"] != frozen["frame_digest"]
            ):
                raise EvidenceVaultError(
                    "v31 证据案例顺序、编号或台词帧与冻结不一致",
                    code="EVIDENCE_FREEZE_MISMATCH",
                )
        validated.append(payload)
        offset += expected_count
    if offset != len(frozen_cases):
        raise EvidenceVaultError(
            "v31 证据未完整覆盖冻结案例",
            code="EVIDENCE_FREEZE_MISMATCH",
        )
    return validated


def _stored_view(
    action: dict[str, Any],
    evidence: dict[str, Any],
    plan: dict[str, Any],
) -> dict[str, Any] | None:
    if not evidence["accepted"]:
        return None
    generated = evidence["generated"]["raw"]
    reviewed = evidence["reviewed"]["raw"]
    if not isinstance(generated, str) or not isinstance(reviewed, str):
        raise ReviewExportError(
            "已接纳证据缺少可重放的原始响应",
            code="EVIDENCE_REPLAY_FAILED",
        )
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
    except Exception:
        raise ReviewExportError(
            "已接纳证据无法通过 v30 呈现合同重放",
            code="EVIDENCE_REPLAY_FAILED",
        ) from None
    view = execution.view
    if (
        view.get("bubble") is None
        or view["bubble"].get("text") != evidence["candidate_text"]
        or view.get("candidate_digest") != evidence["candidate_digest"]
        or view.get("utterance_frame_digest") != evidence["frame_digest"]
    ):
        raise ReviewExportError(
            "重放气泡或摘要与证据不一致",
            code="EVIDENCE_REPLAY_MISMATCH",
        )
    return view


def _collect_positions(
    record: dict[str, Any],
    trajectories: list[dict[str, Any]],
    views_by_id: dict[str, dict[str, Any] | None],
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    frozen_cases = record["dialogue_cases"]
    inventory = {
        row["trajectory"]: row
        for row in record["plan"].get("trajectory_inventory", [])
    }
    expected_cases_by_frame = {
        case["frame_digest"]: case["case_id"] for case in frozen_cases
    }
    positions_by_case: dict[str, list[dict[str, Any]]] = {
        case["case_id"]: [] for case in frozen_cases
    }
    summaries: list[dict[str, Any]] = []
    if len(trajectories) != len(TRAJECTORY_LABELS):
        raise ReviewExportError(
            "v31 轨迹数量与冻结不一致",
            code="TRAJECTORY_REPLAY_FAILED",
        )
    seen_trajectories: set[str] = set()
    for trajectory in trajectories:
        key = trajectory.get("key")
        if key not in TRAJECTORY_LABELS or key in seen_trajectories:
            raise ReviewExportError(
                "v31 轨迹身份无效",
                code="TRAJECTORY_REPLAY_FAILED",
            )
        seen_trajectories.add(key)
        source_run = trajectory["source_run"]
        counts = {"dialogue": 0, "host_record": 0}
        dialogue_positions: list[dict[str, Any]] = []
        for node in source_run.get("nodes", []):
            node_id = node["id"]
            time_label = node["time_label"]
            node_title = node["title"]
            if not isinstance(time_label, str) or not time_label.strip():
                raise ReviewExportError(
                    "v31 轨迹缺少时间标签",
                    code="TRAJECTORY_REPLAY_FAILED",
                )
            for action in node.get("actions", []):
                contract = action["structured_action"]
                mode = timeline.presentation_mode(contract["action_type"])
                counts[mode] += 1
                if mode != "dialogue":
                    continue
                frame = timeline.seal_utterance_frame(action)
                case_id = expected_cases_by_frame.get(frame["frame_digest"])
                if case_id is None:
                    raise ReviewExportError(
                        "v31 对话行动没有对应的冻结案例",
                        code="TRAJECTORY_REPLAY_FAILED",
                    )
                view = views_by_id.get(case_id)
                if view is None:
                    raise ReviewExportError(
                        "v31 轨迹包含未接纳的气泡",
                        code="TRAJECTORY_REPLAY_FAILED",
                    )
                position = {
                    "case_id": case_id,
                    "trajectory": key,
                    "trajectory_label": TRAJECTORY_LABELS[key],
                    "trajectory_short": TRAJECTORY_SHORT_LABELS[key],
                    "run_id": trajectory["run_id"],
                    "action_id": action["id"],
                    "actor_name": action["actor_name"],
                    "node_id": node_id,
                    "node_title": node_title,
                    "time_label": time_label,
                    "bubble_text": view["bubble"]["text"],
                    "labels": view["labels"],
                }
                positions_by_case[case_id].append(position)
                dialogue_positions.append(position)
        expected_inventory = inventory.get(key)
        if (
            expected_inventory is None
            or expected_inventory.get("source_by_mode") != counts
            or expected_inventory.get("source_action_count")
            != counts["dialogue"] + counts["host_record"]
        ):
            raise ReviewExportError(
                "v31 轨迹行动计数与冻结清单不一致",
                code="TRAJECTORY_REPLAY_FAILED",
            )
        summaries.append(
            {
                "key": key,
                "label": TRAJECTORY_LABELS[key],
                "run_id": trajectory["run_id"],
                "dialogue_count": counts["dialogue"],
                "host_record_count": counts["host_record"],
                "dialogue_positions": dialogue_positions,
            }
        )
    for case in frozen_cases:
        actual = [
            (item["trajectory"], item["action_id"])
            for item in positions_by_case[case["case_id"]]
        ]
        expected = [
            (item["trajectory"], item["action_id"])
            for item in case["occurrences"]
        ]
        if actual != expected:
            raise ReviewExportError(
                "v31 对话气泡出现位置与冻结不一致",
                code="TRAJECTORY_REPLAY_FAILED",
            )
    return positions_by_case, summaries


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
            "<div class=\"actual\"><h3>用户最终看到</h3>"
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
        "<h3>用户最终看到</h3>"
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
            "<p class=\"empty\">复核响应不是可展示的 v31 结构，"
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


def _render_overview(
    record: dict[str, Any],
    views_by_id: dict[str, dict[str, Any] | None],
    positions_by_case: dict[str, list[dict[str, Any]]],
) -> str:
    rows: list[str] = []
    for case in record["dialogue_cases"]:
        case_id = case["case_id"]
        action = case["action"]
        view = views_by_id.get(case_id)
        positions = positions_by_case[case_id]
        if view is None:
            speech = "<span class=\"empty\">未能重建已接纳气泡</span>"
            labels = ""
        else:
            speech = (
                f"<div class=\"overview-bubble\">{_escape(view['bubble']['text'])}</div>"
                f"<div class=\"overview-labels\">{_label_chips(view['labels'])}</div>"
            )
            labels = ""
        occurrence_chips = "".join(
            "<span class=\"occ-chip\">"
            f"{_escape(item['trajectory_label'])} · {_escape(item['action_id'])}"
            "</span>"
            for item in positions
        )
        rows.append(
            "<div class=\"overview-row\">"
            f"<div class=\"overview-id\"><a href=\"#case-{_escape(case_id)}\">"
            f"{_escape(case_id)}</a></div>"
            f"<div class=\"overview-actor\">{_escape(action['actor_name'])}"
            f"<br>×{len(positions)} 次出现</div>"
            f"<div class=\"overview-speech\">{speech}{labels}"
            f"<div class=\"occ-list\">{occurrence_chips}</div></div>"
            "</div>"
        )
    return (
        "<section class=\"overview\">"
        f"<h2>十三个真实气泡一览（对应 27 个对话位置）</h2>"
        "<div class=\"overview-list\">"
        + "".join(rows)
        + "</div></section>"
    )


def _render_trajectories(
    summaries: list[dict[str, Any]],
) -> str:
    blocks: list[str] = []
    for summary in summaries:
        rows: list[str] = []
        for position in summary["dialogue_positions"]:
            labels = _label_chips(position["labels"])
            rows.append(
                "<li class=\"tl-row\">"
                "<div class=\"tl-time\">"
                f"<time>{_escape(position['time_label'])}</time>"
                f"<span class=\"tl-node\">{_escape(position['node_id'])} · "
                f"{_escape(position['node_title'])}</span>"
                "</div>"
                "<div class=\"tl-speech\">"
                "<div class=\"tl-meta\">"
                f"<a href=\"#case-{_escape(position['case_id'])}\">"
                f"{_escape(position['case_id'])}</a> · "
                f"{_escape(position['action_id'])} · "
                f"{_escape(position['actor_name'])}</div>"
                f"<div class=\"tl-bubble\">{_escape(position['bubble_text'])}</div>"
                f"<div class=\"overview-labels\">{labels}</div>"
                "</div></li>"
            )
        blocks.append(
            "<section class=\"trajectory\">"
            "<div class=\"trajectory-head\">"
            f"<h2>{_escape(summary['label'])}</h2>"
            f"<code>{_escape(summary['run_id'])}</code>"
            f"<span class=\"badge accepted\">{summary['dialogue_count']} 个人物气泡</span>"
            f"<span class=\"meta\">{summary['host_record_count']} 条主机记录不送模型</span>"
            "</div>"
            f"<ol class=\"tl-list\">{''.join(rows)}</ol>"
            "</section>"
        )
    return (
        "<section class=\"overview\">"
        "<h2>三条轨迹时间线对照（按模拟时间排列的人物气泡）</h2>"
        "<p class=\"audit-note\">同一封存帧在不同轨迹中复用同一个已接纳气泡；"
        "这里只列人物气泡。计划、直接行动、观察与公平检查属于主机时间线记录，"
        "由机制固定，不进入生成请求。</p>"
        f"<div class=\"timelines\">{''.join(blocks)}</div>"
        "</section>"
    )


def _render_case(
    case: dict[str, Any],
    evidence: dict[str, Any],
    view: dict[str, Any] | None,
    positions: list[dict[str, Any]],
) -> str:
    case_id = case["case_id"]
    action = case["action"]
    contract = action["structured_action"]
    decision = contract["decision"]
    frame = timeline.seal_utterance_frame(action)
    policy = timeline.ACTION_POLICIES[contract["action_type"]]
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
    sealed_frame = json.dumps(
        frame,
        ensure_ascii=False,
        indent=2,
    )
    occurrence_rows = "".join(
        "<li>"
        f"<span class=\"occurrence-when\">{_escape(item['trajectory_label'])}"
        f" · {_escape(item['time_label'])}</span>"
        f" · {_escape(item['node_id'])} {_escape(item['node_title'])}"
        f" · 行动 {_escape(item['action_id'])}"
        f" · 行动者 {_escape(item['actor_name'])}"
        "</li>"
        for item in positions
    )
    return (
        f"<section class=\"case\" id=\"case-{_escape(case_id)}\" "
        f"data-case-id=\"{_escape(case_id)}\" "
        f"data-occurrence-count=\"{len(positions)}\" "
        "data-has-evidence=\"yes\">"
        "<header class=\"case-head\">"
        f"<h2>{_escape(case_id)} · {_escape(policy.text)}</h2>"
        f"<span class=\"badge {badge_class}\">{result_label}</span>"
        f"<code class=\"result-code\">{_escape(result_code)}</code>"
        f"<span class=\"meta\">行动者：{_escape(action['actor_name'])} · "
        f"出现 {len(positions)} 次</span>"
        "</header>"
        "<div class=\"occurrences\">"
        "<b>出现位置（同一封存帧，共 "
        f"{len(positions)} 处）</b><ul>{occurrence_rows}</ul></div>"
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
        "<h4>同 Flash 二次复核的逐原子理由（非独立裁判）</h4>"
        f"{_render_auto_review(evidence)}"
        "</div></div>"
        "<fieldset class=\"human\">"
        "<legend>人工判断（按独立气泡评分一次，兼顾它出现的全部位置）</legend>"
        f"{_render_ratings(case_id)}"
        f"<label class=\"note-label\" for=\"note__{_escape(case_id)}\">备注</label>"
        f"<textarea id=\"note__{_escape(case_id)}\" "
        f"name=\"{_escape(case_id)}__note\" rows=\"3\"></textarea>"
        "</fieldset>"
        "<details class=\"host-atoms\"><summary>负责人详情：行动者依据与私有理由"
        "（不进入气泡生成请求）</summary>"
        f"<p class=\"audit-note\"><b>私有理由：</b>{_escape(action.get('private_reason', ''))}</p>"
        f"{_render_sources(action)}"
        "</details>"
        "<details><summary>封存台词帧（进入生成与复核的合同）</summary>"
        f"<pre>{_escape(sealed_frame)}</pre></details>"
        "<details><summary>完整结构化行动合同（旧 public_text 不作为 v31 气泡）"
        "</summary>"
        f"<pre>{_escape(fixed_contract)}</pre></details>"
        "<details><summary>原始生成响应</summary>"
        f"<pre>{_escape(_pretty_json_or_raw(evidence['generated']))}</pre></details>"
        "<details><summary>原始复核响应</summary>"
        f"<pre>{_escape(_pretty_json_or_raw(evidence['reviewed']))}</pre></details>"
        "</section>"
    )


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
        meta_free: answer("meta_free"),
        boundary_outside: answer("boundary_outside"),
        timeline_fit: answer("timeline_fit"),
        occurrence_count: Number(card.dataset.occurrenceCount),
        note: card.querySelector(`textarea[name="${id}__note"]`).value
      };
    });
    const payload = {
      schema: "relationship-fitting-room-v31-human-ratings-v1",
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
    link.download = `v31-human-ratings-${runId.slice(0, 8)}.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
})();
"""


def render_review_html(
    payloads: list[object],
    record: object,
    trajectories: list[dict[str, Any]] | None = None,
) -> str:
    frozen = _validate_record_shape(record)
    validated_payloads = _validate_batches(payloads, frozen)
    frozen_cases = frozen["dialogue_cases"]
    evidence_by_id = {
        evidence["case_id"]: evidence
        for payload in validated_payloads
        for evidence in payload["cases"]
    }
    views_by_id: dict[str, dict[str, Any] | None] = {}
    for case in frozen_cases:
        case_id = case["case_id"]
        views_by_id[case_id] = _stored_view(
            case["action"],
            evidence_by_id[case_id],
            frozen["plan"],
        )
    if trajectories is None:
        trajectories = v31_runner._build_trajectories()
    positions_by_case, summaries = _collect_positions(
        frozen,
        trajectories,
        views_by_id,
    )
    all_accepted = all(
        evidence["accepted"] for evidence in evidence_by_id.values()
    )
    if all_accepted:
        try:
            assembly = v31_runner._assemble_from_evidence(
                frozen,
                trajectories,
                validated_payloads,
            )
        except Exception:
            raise ReviewExportError(
                "v31 证据无法无网络重放回三条轨迹",
                code="TRAJECTORY_REPLAY_FAILED",
            ) from None
        expected_counts = {
            summary["key"]: summary["dialogue_count"] for summary in summaries
        }
        if (
            assembly.get("trajectory_assembly_complete", True) is not True
            or assembly.get("dialogue_positions_verified")
            != sum(expected_counts.values())
            or any(
                item.get("verified_bubbles") != expected_counts.get(item["trajectory"])
                for item in assembly["assembled_trajectories"]
            )
        ):
            raise ReviewExportError(
                "v31 无网络重放计数不一致",
                code="TRAJECTORY_REPLAY_FAILED",
            )
    accepted = sum(
        bool(evidence["accepted"]) for evidence in evidence_by_id.values()
    )
    rejected = len(evidence_by_id) - accepted
    run_id = validated_payloads[0]["run_id"]
    positions_total = sum(
        len(items) for items in positions_by_case.values()
    )
    overview = _render_overview(frozen, views_by_id, positions_by_case)
    timeline_section = _render_trajectories(summaries)
    cards = "".join(
        _render_case(
            case,
            evidence_by_id[case["case_id"]],
            views_by_id[case["case_id"]],
            positions_by_case[case["case_id"]],
        )
        for case in frozen_cases
    )
    return (
        "<!doctype html>\n"
        "<html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        "<meta http-equiv=\"Content-Security-Policy\" "
        "content=\"default-src 'none'; style-src 'unsafe-inline'; "
        "script-src 'unsafe-inline'; connect-src 'none'; img-src 'none'; "
        "object-src 'none'; base-uri 'none'; form-action 'none'\">"
        "<title>关系试衣间 v31 多轨迹气泡人工复核</title>"
        f"<style>{v24_review_export._STYLE}{_EXTRA_STYLE}</style></head>"
        f"<body data-run-id=\"{_escape(run_id)}\"><main>"
        "<div class=\"top\"><div>"
        "<h1>v31 多轨迹气泡人工复核</h1>"
        "<p class=\"meta\">关系试衣间 v31 · 生成与复核均为 "
        "<code>deepseek-flash</code> · 同模型二次复核不具独立性<br>"
        f"运行 {_escape(run_id)}</p>"
        "</div><div class=\"actions\">"
        "<button type=\"button\" id=\"download-ratings\">下载评分 JSON</button>"
        "</div></div>"
        "<p class=\"notice\">本文件含完整真实气泡、行动者依据、私有理由、"
        "复核结果与原始响应，仅供本机人工复核；不要上传、转发或放入公开仓库。</p>"
        "<p class=\"notice\"><b>v31 复核重点：</b>先读顶部十三个真实气泡，"
        "再对照三条轨迹中的时间位置和复用关系。每个独立封存帧只评分一次，"
        "同一气泡在不同分支中原样复用；模拟范围、现实边界和是否由本人决定"
        "必须留在气泡外标签。41 个主机记录不调用模型，因此不作为人物气泡列在本页。</p>"
        "<div class=\"summary five\">"
        f"<div class=\"metric\"><b>{len(frozen_cases)}</b><span>独立真实气泡</span></div>"
        f"<div class=\"metric\"><b>{positions_total}</b><span>轨迹气泡位置</span></div>"
        f"<div class=\"metric\"><b>{len(summaries)}</b><span>重放轨迹</span></div>"
        f"<div class=\"metric\"><b>{accepted}</b><span>自动接纳</span></div>"
        f"<div class=\"metric\"><b>{rejected}</b><span>自动拒绝</span></div>"
        "</div>"
        f"{overview}{timeline_section}{cards}"
        "</main><script>"
        f"{_SCRIPT}</script></body></html>\n"
    )


def _validate_output_target(output: Path) -> Path:
    path = Path(output).expanduser().resolve()
    if _inside_repository(path):
        raise ReviewExportError(
            "v31 明文复核页必须写入仓库外",
            code="EXPORT_INSIDE_REPOSITORY",
        )
    if path.suffix.lower() not in {".html", ".htm"}:
        raise ReviewExportError(
            "复核页输出必须为 .html 文件",
            code="EXPORT_SUFFIX_INVALID",
        )
    return path


def write_review_html(
    output: Path,
    html_text: str,
    *,
    confirmation: str | None,
) -> Path:
    if confirmation != EXPORT_CONFIRMATION:
        raise ReviewExportError(
            "导出 v31 明文复核页需要明确确认标记",
            code="EXPORT_CONFIRMATION_REQUIRED",
        )
    path = _validate_output_target(output)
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
    vault_paths: list[Path],
    output: Path,
    *,
    confirmation: str | None,
    freeze_path: Path = FREEZE_PATH,
    cipher: Any = None,
) -> dict[str, Any]:
    if confirmation != EXPORT_CONFIRMATION:
        raise ReviewExportError(
            "导出 v31 明文复核页需要明确确认标记",
            code="EXPORT_CONFIRMATION_REQUIRED",
        )
    target = _validate_output_target(output)
    if target.exists():
        raise FileExistsError("复核页输出已存在，不覆盖")
    paths = [Path(item).expanduser().resolve() for item in vault_paths]
    if len(paths) != len(set(paths)):
        raise ReviewExportError(
            "v31 明文导出不能重复传入同一证据库",
            code="VAULT_PATH_DUPLICATE",
        )
    record = v31_runner.load_freeze(freeze_path)
    _validate_record_shape(record)
    expected_batches = (
        len(record["dialogue_cases"]) + record["evidence_batch_size"] - 1
    ) // record["evidence_batch_size"]
    if len(paths) != expected_batches:
        raise ReviewExportError(
            "v31 明文导出需要全部证据批次",
            code="VAULT_COUNT_INVALID",
        )
    before = {
        str(path): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in paths
    }
    payloads: list[dict[str, Any]] = []
    for path in paths:
        payloads.append(EvidenceVault(path, cipher=cipher).load())
    html_text = render_review_html(payloads, record)
    written = write_review_html(
        target,
        html_text,
        confirmation=confirmation,
    )
    after = {
        str(path): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in paths
    }
    if after != before:
        raise ReviewExportError(
            "v31 证据库在导出期间发生变化",
            code="EVIDENCE_CHANGED",
        )
    encoded = written.read_bytes()
    cases = [
        evidence
        for payload in payloads
        for evidence in payload["cases"]
    ]
    return {
        "output": str(written),
        "bytes": len(encoded),
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "run_id": payloads[0]["run_id"],
        "records": len(cases),
        "accepted": sum(bool(item["accepted"]) for item in cases),
        "rejected": sum(not item["accepted"] for item in cases),
        "batches": [len(payload["cases"]) for payload in payloads],
        "dialogue_positions_verified": sum(
            len(case["occurrences"]) for case in record["dialogue_cases"]
        ),
        "vault_sha256_before": before,
        "vault_sha256_after": after,
        "vault_unchanged": True,
        "plaintext_exported": True,
        "real_model_calls": 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v31 本机离线明文复核页导出（不调用模型）"
    )
    parser.add_argument(
        "--vault",
        type=Path,
        action="append",
        required=True,
        help="DPAPI 证据批次；需要按顺序为全部批次各传一次",
    )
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
        v31_runner.DevelopmentError,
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
    "RATINGS_SCHEMA",
    "ReviewExportError",
    "export_review",
    "main",
    "render_review_html",
    "write_review_html",
]
