"""Render the v28 evidence as a local, user-facing complete timeline.

This isolated view combines the seven stored Flash bubbles from the
authorized v28 development run with the thirteen deterministic host records
from the same frozen source run. It never calls a model and only writes
plaintext outside the repository.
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
PROJECT = HERE.parents[3]
for directory in (V24_ROOT, V28_ROOT, HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from evidence_vault import (  # noqa: E402
    EvidenceVault,
    EvidenceVaultError,
)
import run_timeline_development as v28_runner  # noqa: E402
import timeline_presentation as timeline  # noqa: E402


EXPORT_CONFIRMATION = "V28_USER_TIMELINE_LOCAL_EXPORT"
FREEZE_PATH = V28_ROOT / "artifacts" / "development-freeze-v1.json"
VIEW_SCHEMA = "relationship-fitting-room-v28-user-timeline-view-v1"
MAX_HTML_BYTES = 4 * 1024 * 1024


class UserTimelineError(RuntimeError):
    """Failure safe to report without exposing bubble text or credentials."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


class _StoredEvidenceGenerator:
    def __init__(
        self,
        provider_id: str,
        stored: dict[str, dict[str, Any]],
    ) -> None:
        self.provider_id = provider_id
        self.model_id = timeline.ALLOWED_MODEL_ID
        self._stored = stored
        self._calls = 0

    def snapshot(self) -> dict[str, int]:
        return {
            "generation_calls": self._calls,
            "external_model_calls": 0,
        }

    def generate(self, request: dict[str, Any]) -> str:
        digest = request["utterance_frame"]["frame_digest"]
        evidence = self._stored.get(digest)
        if evidence is None or evidence["generation_used"]:
            raise UserTimelineError(
                "缺少或重复使用已保存的生成响应",
                code="STORED_GENERATION_MISMATCH",
            )
        evidence["generation_used"] = True
        self._calls += 1
        return evidence["generated_raw"]


class _StoredEvidenceReviewer:
    def __init__(
        self,
        reviewer_id: str,
        stored: dict[str, dict[str, Any]],
    ) -> None:
        self.reviewer_id = reviewer_id
        self.model_id = timeline.ALLOWED_MODEL_ID
        self._stored = stored
        self._calls = 0

    def snapshot(self) -> dict[str, int]:
        return {
            "review_calls": self._calls,
            "external_model_calls": 0,
        }

    def review(self, request: dict[str, Any]) -> str:
        digest = request["utterance_frame"]["frame_digest"]
        evidence = self._stored.get(digest)
        if evidence is None or evidence["review_used"]:
            raise UserTimelineError(
                "缺少或重复使用已保存的复核响应",
                code="STORED_REVIEW_MISMATCH",
            )
        evidence["review_used"] = True
        self._calls += 1
        return evidence["reviewed_raw"]


def _escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def _inside_repository(path: Path) -> bool:
    try:
        path.relative_to(PROJECT.resolve())
        return True
    except ValueError:
        return False


def _stored_raw_by_frame(
    payload: dict[str, Any],
    record: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    if payload["freeze_sha256"] != record["freeze_sha256"]:
        raise UserTimelineError(
            "证据库与 v28 冻结不匹配",
            code="EVIDENCE_FREEZE_MISMATCH",
        )
    policy = payload["model_policy"]
    if (
        policy["generator_model_id"] != timeline.ALLOWED_MODEL_ID
        or policy["reviewer_model_id"] != timeline.ALLOWED_MODEL_ID
    ):
        raise UserTimelineError(
            "证据库模型策略不是 v28 冻结的 Flash 策略",
            code="EVIDENCE_MODEL_POLICY_INVALID",
        )
    actions = record["dialogue_actions"]
    cases = payload["cases"]
    if len(actions) != 7 or len(cases) != len(actions):
        raise UserTimelineError(
            "证据数量与冻结的七个气泡不一致",
            code="EVIDENCE_COUNT_INVALID",
        )
    by_sequence: dict[int, dict[str, Any]] = {}
    for case in cases:
        sequence = case["sequence"]
        if sequence in by_sequence:
            raise UserTimelineError(
                "证据序号重复",
                code="EVIDENCE_SEQUENCE_INVALID",
            )
        by_sequence[sequence] = case
    if set(by_sequence) != set(range(1, len(actions) + 1)):
        raise UserTimelineError(
            "证据序号缺失",
            code="EVIDENCE_SEQUENCE_INVALID",
        )
    stored: dict[str, dict[str, Any]] = {}
    for sequence, action in enumerate(actions, start=1):
        case = by_sequence[sequence]
        frame_digest = timeline.seal_utterance_frame(action)["frame_digest"]
        generated_raw = case["generated"]["raw"]
        reviewed_raw = case["reviewed"]["raw"]
        if (
            case["case_id"] != action["id"]
            or case["sequence"] != sequence
            or case["frame_digest"] != frame_digest
            or not case["accepted"]
            or case["verdict"] != "faithful"
            or not isinstance(generated_raw, str)
            or not isinstance(reviewed_raw, str)
            or frame_digest in stored
        ):
            raise UserTimelineError(
                "已保存的真实气泡证据不完整或与冻结不一致",
                code="EVIDENCE_CASE_INVALID",
            )
        stored[frame_digest] = {
            "generated_raw": generated_raw,
            "reviewed_raw": reviewed_raw,
            "generation_used": False,
            "review_used": False,
        }
    return stored


def _actor_theme(index: int) -> str:
    return ("teal", "orange", "blue")[index % 3]


def _public_labels(view: dict[str, Any]) -> list[dict[str, str]]:
    roles = {"primary", "boundary", "scope"}
    return [
        {
            "text": str(label["text"]),
            "role": str(label["role"]) if label["role"] in roles else "meta",
        }
        for label in view["labels"]
    ]


def build_public_timeline(
    record: dict[str, Any],
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Replay stored responses locally and return only user-facing data."""

    stored = _stored_raw_by_frame(payload, record)
    plan = record["plan"]
    generator = _StoredEvidenceGenerator(
        plan["generator"]["provider_id"],
        stored,
    )
    reviewer = _StoredEvidenceReviewer(
        plan["reviewer"]["reviewer_id"],
        stored,
    )
    source = v28_runner._source_run()
    if source["trace_sha256"] != record["source_trace_sha256"]:
        raise UserTimelineError(
            "v28 源时间线摘要与冻结不一致",
            code="SOURCE_TRACE_MISMATCH",
        )
    presented = timeline.present_timeline(source, generator, reviewer)
    if (
        generator.snapshot()["generation_calls"] != 7
        or reviewer.snapshot()["review_calls"] != 7
        or any(
            not item["generation_used"] or not item["review_used"]
            for item in stored.values()
        )
    ):
        raise UserTimelineError(
            "未精确使用全部七个已保存的气泡响应",
            code="STORED_EVIDENCE_COVERAGE_INVALID",
        )
    entries = presented["natural_timeline_entries"]
    if (
        len(entries) != 20
        or sum(item["mode"] == "dialogue" for item in entries) != 7
        or sum(item["mode"] == "host_record" for item in entries) != 13
    ):
        raise UserTimelineError(
            "完整时间线不是预期的二十个行动",
            code="SOURCE_TIMELINE_INVALID",
        )
    actions_by_id = {
        action["id"]: action
        for node in presented["nodes"]
        for action in node["actions"]
    }
    actor_themes: dict[str, str] = {}
    participants: list[str] = []
    groups: list[dict[str, Any]] = []
    group_by_id: dict[str, dict[str, Any]] = {}
    for entry in entries:
        action = actions_by_id[entry["action_id"]]
        actor_id = action["actor_id"]
        if actor_id not in actor_themes:
            actor_themes[actor_id] = _actor_theme(len(participants))
            participants.append(action["actor_name"])
        view = action["natural_presentation"]
        if entry["mode"] == "dialogue":
            bubble = view.get("bubble")
            if not isinstance(bubble, dict) or not isinstance(
                bubble.get("text"),
                str,
            ):
                raise UserTimelineError(
                    "人物气泡无法从已保存证据重建",
                    code="DIALOGUE_VIEW_INVALID",
                )
            text = bubble["text"]
        else:
            host_record = view.get("host_record")
            if not isinstance(host_record, dict) or not isinstance(
                host_record.get("text"),
                str,
            ):
                raise UserTimelineError(
                    "主机时间线记录无效",
                    code="HOST_RECORD_VIEW_INVALID",
                )
            text = host_record["text"]
        public_entry = {
            "action_id": entry["action_id"],
            "actor_name": entry["actor_name"],
            "actor_theme": actor_themes[actor_id],
            "mode": entry["mode"],
            "action_type": entry["action_type"],
            "time_label": entry["time_label"],
            "node_id": entry["node_id"],
            "text": text,
            "labels": _public_labels(view),
        }
        node_id = entry["node_id"]
        group = group_by_id.get(node_id)
        if group is None:
            group = {
                "node_id": node_id,
                "time_label": entry["time_label"],
                "entries": [],
            }
            group_by_id[node_id] = group
            groups.append(group)
        group["entries"].append(public_entry)

    result = presented["result"]
    stats = result["stats"]
    time_by_node = {group["node_id"]: group["time_label"] for group in groups}

    def _outcome_row(item: dict[str, Any]) -> dict[str, str]:
        node_id = str(item["node_id"])
        return {
            "id": str(item.get("id", "")),
            "node_id": node_id,
            "time_label": time_by_node.get(node_id, ""),
            "title": str(item.get("title", "")),
            "summary": str(item.get("summary", "")),
        }

    open_items = [
        _outcome_row(item)
        for item in result.get("open_items", [])
        if isinstance(item, dict)
    ]
    pending_human = []
    for item in result.get("pending_human_decisions", []):
        if not isinstance(item, dict):
            continue
        pending_human.append(
            {
                "id": str(item.get("id", "")),
                "node_id": str(item.get("node_id", "")),
                "time": str(item.get("time", "")),
                "question": str(item.get("question", "")),
                "why_not_agent": str(item.get("why_not_agent", "")),
                "context": str(item.get("context", "")),
                "simulation_default": str(
                    item.get("simulation_default", "")
                ),
                "impact": str(item.get("impact", "")),
                "status": str(item.get("status", "")),
            }
        )
    if len(participants) != 2:
        raise UserTimelineError(
            "当前合成场景需要两位参与者",
            code="PARTICIPANT_INVALID",
        )
    title = f"{participants[0]}与{participants[1]}的宿舍生活"
    policy = payload["model_policy"]
    return {
        "schema": VIEW_SCHEMA,
        "run_id": payload["run_id"],
        "title": title,
        "participants": participants,
        "model_id": policy["generator_model_id"],
        "review_same_model": bool(policy["same_model_two_call_review"]),
        "summary": {
            "days": int(stats["planned_days"]),
            "simulated_hours": int(stats["simulated_hours"]),
            "nodes": len(groups),
            "actions": len(entries),
            "bubbles": sum(item["mode"] == "dialogue" for item in entries),
            "host_records": sum(
                item["mode"] == "host_record" for item in entries
            ),
            "simulated_arrangements": len(stats["simulated_arrangements"]),
            "open_items": len(open_items),
            "pending_human": len(pending_human),
        },
        "groups": groups,
        "outcomes": {
            "open_items": open_items,
            "pending_human": pending_human,
        },
    }


_PLAY_ICON = (
    '<svg class="button-icon play-icon" viewBox="0 0 24 24" '
    'width="18" height="18" aria-hidden="true" fill="currentColor">'
    '<path d="M8 5.14v13.72a1 1 0 0 0 1.5.86l11-6.86a1 1 0 0 0 0-1.72l-11-6.86A1 1 0 0 0 8 5.14Z"/>'
    "</svg>"
)
_STOP_ICON = (
    '<svg class="button-icon stop-icon" viewBox="0 0 24 24" '
    'width="18" height="18" aria-hidden="true" fill="currentColor">'
    '<rect x="6" y="6" width="12" height="12" rx="1.5"/></svg>'
)

_STYLE = r"""
:root{
  --ink:#17212b;--muted:#617080;--faint:#8795a1;--line:#dbe3e9;
  --canvas:#f2f6f7;--surface:#ffffff;--surface-soft:#f8fafb;
  --teal:#0f766e;--teal-deep:#0b5f59;--teal-soft:#e6f4f1;
  --orange:#b83a16;--orange-deep:#933014;--orange-soft:#fff0e8;
  --blue:#315b8a;--blue-soft:#eaf1f8;--amber:#a65308;--amber-soft:#fff7e5;
  --shadow:0 10px 28px rgba(36,52,66,.07);
}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{
  margin:0;background:var(--canvas);color:var(--ink);
  font-family:"Microsoft YaHei UI","Microsoft YaHei","PingFang SC","Noto Sans SC",system-ui,sans-serif;
  line-height:1.62;-webkit-font-smoothing:antialiased;
}
button{font:inherit}
.page-header{background:var(--surface);border-bottom:1px solid var(--line)}
.header-inner{max-width:1080px;margin:0 auto;padding:30px 28px 26px;min-width:0}
.eyebrow{margin:0 0 7px;color:var(--teal-deep);font-size:13px;font-weight:700;letter-spacing:0}
h1{margin:0 0 9px;font-size:31px;line-height:1.25;letter-spacing:0;font-weight:760}
.lede{margin:0;color:var(--muted);font-size:15px;max-width:720px;overflow-wrap:anywhere}
.provenance{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}
.provenance-chip{
  display:inline-flex;align-items:center;min-height:28px;padding:3px 10px;
  border:1px solid var(--line);border-radius:999px;background:var(--surface-soft);
  color:var(--muted);font-size:12px;font-weight:650;white-space:nowrap
}
.provenance-chip.primary{color:var(--teal-deep);background:var(--teal-soft);border-color:#b9ddd7}
.summary-band{background:var(--surface);border-bottom:1px solid var(--line)}
.summary-grid{
  max-width:1080px;margin:0 auto;display:grid;grid-template-columns:repeat(4,minmax(0,1fr));
  padding:0 28px
}
.summary-item{padding:18px 18px 17px;border-left:1px solid var(--line);min-width:0}
.summary-item:first-child{border-left:0;padding-left:0}
.summary-item:last-child{padding-right:0}
.summary-value{display:block;font-size:25px;line-height:1.15;font-weight:760;letter-spacing:0}
.summary-label{display:block;margin-top:5px;color:var(--muted);font-size:12px;font-weight:600}
main{max-width:1080px;margin:0 auto;padding:0 28px 56px}
.replay-dock{
  position:sticky;top:0;z-index:20;display:flex;align-items:center;justify-content:space-between;
  gap:16px;margin:0 -1px;padding:14px 2px;background:rgba(242,246,247,.96);
  border-bottom:1px solid var(--line);backdrop-filter:blur(8px)
}
.dock-copy{display:flex;align-items:baseline;gap:11px;min-width:0}
.dock-title{font-size:17px;font-weight:760}
.dock-progress{color:var(--muted);font-size:12px;white-space:nowrap}
.replay-button{
  appearance:none;border:1px solid var(--teal-deep);border-radius:8px;background:var(--teal-deep);
  color:#fff;min-height:40px;padding:8px 14px;display:inline-flex;align-items:center;gap:7px;
  font-size:13px;font-weight:700;cursor:pointer;white-space:nowrap
}
.replay-button:hover{background:#084f4a}
.replay-button:focus-visible{outline:3px solid rgba(15,118,110,.25);outline-offset:2px}
.replay-button .stop-icon{display:none}
.replay-button.is-playing{background:var(--surface);color:var(--teal-deep)}
.replay-button.is-playing .play-icon{display:none}
.replay-button.is-playing .stop-icon{display:inline}
.timeline{
  margin-top:14px;background:var(--surface);border:1px solid var(--line);border-radius:8px;
  box-shadow:var(--shadow);overflow:clip
}
.time-group{
  position:relative;display:grid;grid-template-columns:104px 28px minmax(0,1fr);
  gap:0 12px;padding:24px 24px 24px 20px;min-width:0
}
.time-group + .time-group{border-top:1px solid #e8edf1}
.time-copy{padding-top:1px;text-align:right;min-width:0}
.time-day{display:block;color:var(--teal-deep);font-size:13px;font-weight:760;white-space:nowrap}
.time-clock{display:block;color:var(--ink);font-size:20px;line-height:1.25;font-weight:720;font-variant-numeric:tabular-nums;white-space:nowrap}
.axis{position:relative;min-width:0}
.axis:before{content:"";position:absolute;top:-24px;bottom:-24px;left:50%;width:2px;background:#e1e8ed;transform:translateX(-50%)}
.time-group:first-child .axis:before{top:4px}
.time-group:last-child .axis:before{bottom:calc(100% - 10px)}
.axis-dot{
  position:absolute;top:5px;left:50%;width:11px;height:11px;border-radius:50%;
  background:var(--surface);border:3px solid var(--teal);transform:translateX(-50%);z-index:1
}
.events{display:grid;gap:11px;min-width:0}
.event-row{min-width:0;border-radius:8px;transition:opacity .18s ease,outline-color .18s ease,background .18s ease}
.event-meta{display:flex;align-items:center;flex-wrap:wrap;gap:7px;margin-bottom:5px;min-width:0}
.actor-name{font-size:13px;font-weight:760}
.actor-dot{width:8px;height:8px;border-radius:50%;display:inline-block;margin-right:5px;vertical-align:1px}
.actor-wrap{display:inline-flex;align-items:center;min-width:0}
[data-actor-theme="teal"] .actor-dot{background:var(--teal)}
[data-actor-theme="orange"] .actor-dot{background:var(--orange)}
[data-actor-theme="blue"] .actor-dot{background:var(--blue)}
.channel-label,.action-ref{color:var(--faint);font-size:11px;font-weight:600}
.action-ref{margin-left:auto;font-variant-numeric:tabular-nums}
.speech-wrap{display:flex;flex-wrap:wrap;align-items:flex-start;gap:8px 10px;min-width:0}
.speech-bubble{
  max-width:min(760px,100%);padding:11px 14px;border-radius:8px 8px 8px 2px;
  color:#fff;font-size:15px;line-height:1.65;overflow-wrap:anywhere;min-width:0
}
[data-actor-theme="teal"] .speech-bubble{background:var(--teal-deep)}
[data-actor-theme="orange"] .speech-bubble{background:var(--orange)}
[data-actor-theme="blue"] .speech-bubble{background:var(--blue)}
.labels{display:flex;flex-wrap:wrap;gap:6px;align-items:center;min-width:0}
.speech-wrap .labels{padding-top:2px}
.chip{
  display:inline-flex;align-items:center;min-height:23px;padding:2px 8px;border-radius:999px;
  font-size:11px;font-weight:700;line-height:1.4;border:1px solid transparent;overflow-wrap:anywhere
}
.chip.primary{color:var(--teal-deep);background:var(--teal-soft);border-color:#b9ddd7}
.chip.scope{color:#5b6773;background:#edf1f4;border-color:#dbe3e9}
.chip.boundary{color:var(--amber);background:var(--amber-soft);border-color:#efd7a6}
.chip.meta{color:var(--muted);background:var(--surface-soft);border-color:var(--line)}
.event-row[data-mode="host_record"]{
  padding:11px 13px;background:var(--surface-soft);border:1px solid #e5ebf0
}
.host-text{margin:0;color:#314151;font-size:14px;line-height:1.7;overflow-wrap:anywhere}
.event-row[data-mode="host_record"] .labels{margin-top:5px}
.event-row.is-current{outline:2px solid var(--teal);outline-offset:3px;background:#f0faf8}
body.is-replaying .event-row:not(.is-visited):not(.is-current){opacity:.34}
.event-row.is-visited{opacity:1}
.outcomes{margin-top:30px;display:grid;gap:25px;min-width:0}
.outcome-heading{display:flex;align-items:baseline;justify-content:space-between;gap:14px;margin-bottom:10px}
.outcome-heading h2{margin:0;font-size:21px;line-height:1.3;letter-spacing:0}
.outcome-caption{color:var(--muted);font-size:12px}
.outcome-summary{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0;background:var(--surface);border:1px solid var(--line);border-radius:8px;overflow:clip}
.outcome-metric{padding:17px 18px;border-left:1px solid var(--line);min-width:0}
.outcome-metric:first-child{border-left:0}
.outcome-metric b{display:block;font-size:24px;line-height:1.1}
.outcome-metric span{display:block;margin-top:5px;color:var(--muted);font-size:12px;font-weight:600}
.outcome-section{min-width:0}
.outcome-section h3{margin:0 0 9px;font-size:16px;line-height:1.4}
.open-list{margin:0;padding:0;list-style:none;background:var(--surface);border:1px solid var(--line);border-radius:8px;overflow:clip}
.open-item{padding:14px 16px;min-width:0}
.open-item + .open-item{border-top:1px solid #e8edf1}
.open-title{margin:0 0 4px;font-size:14px;font-weight:750;overflow-wrap:anywhere}
.open-summary{margin:0;color:var(--muted);font-size:13px;overflow-wrap:anywhere}
.outcome-time{color:var(--faint);font-size:11px;font-weight:600;white-space:nowrap}
.pending-box{
  background:var(--amber-soft);border-left:4px solid var(--amber);border-radius:0 8px 8px 0;
  padding:15px 17px;min-width:0
}
.pending-question{margin:0 0 8px;font-size:14px;font-weight:750;overflow-wrap:anywhere}
.pending-context{margin:0 0 10px;color:#594a32;font-size:13px;overflow-wrap:anywhere}
.pending-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px 18px;margin:0}
.pending-grid div{min-width:0}
.pending-grid dt{margin:0 0 2px;color:#7b5a26;font-size:11px;font-weight:750}
.pending-grid dd{margin:0;color:#514536;font-size:12px;overflow-wrap:anywhere}
.empty-outcome{margin:0;padding:14px 16px;background:var(--surface);border:1px solid var(--line);border-radius:8px;color:var(--muted);font-size:13px}
.page-footer{margin-top:30px;padding-top:16px;border-top:1px solid var(--line);color:var(--muted);font-size:12px;overflow-wrap:anywhere}
@media(max-width:760px){
  .header-inner{padding:24px 18px 21px}
  h1{font-size:26px}
  .summary-grid{padding:0 18px}
  .summary-item{padding:15px 12px}
  main{padding:0 18px 42px}
  .time-group{grid-template-columns:76px 20px minmax(0,1fr);gap:0 8px;padding:21px 15px 21px 12px}
  .time-clock{font-size:17px}
  .outcome-summary{grid-template-columns:1fr}
  .outcome-metric{border-left:0;border-top:1px solid var(--line)}
  .outcome-metric:first-child{border-top:0}
  .pending-grid{grid-template-columns:1fr}
}
@media(max-width:500px){
  .header-inner{padding:21px 16px 18px}
  h1{font-size:23px}
  .lede{font-size:14px}
  .summary-grid{padding:0 16px;grid-template-columns:repeat(2,minmax(0,1fr))}
  .summary-item{padding:13px 0}
  .summary-item:nth-child(2){border-left:1px solid var(--line);padding-left:16px}
  .summary-item:nth-child(3),.summary-item:nth-child(4){border-top:1px solid var(--line)}
  .summary-item:nth-child(4){border-left:1px solid var(--line);padding-left:16px}
  .summary-item:nth-child(3){padding-right:0}
  main{padding:0 12px 36px}
  .replay-dock{padding:11px 4px;gap:9px}
  .dock-copy{display:block}
  .dock-title{display:block;font-size:16px}
  .dock-progress{display:block;margin-top:1px;font-size:11px;white-space:normal}
  .replay-button{min-height:38px;padding:7px 11px;font-size:12px}
  .timeline{margin-top:10px}
  .time-group{grid-template-columns:61px 16px minmax(0,1fr);gap:0 6px;padding:18px 11px 18px 9px}
  .time-day{font-size:12px}
  .time-clock{font-size:15px}
  .speech-bubble{width:100%;max-width:100%;padding:10px 12px;font-size:14px}
  .speech-wrap .labels{padding-left:1px}
  .event-row[data-mode="host_record"]{padding:10px 11px}
  .open-item{padding:13px 14px}
  .outcome-heading{display:block}
  .outcome-caption{display:block;margin-top:3px}
}
@media(prefers-reduced-motion:reduce){
  html{scroll-behavior:auto}
  .event-row{transition:none}
}
"""


def _render_labels(labels: list[dict[str, str]]) -> str:
    return "".join(
        f'<span class="chip {_escape(label["role"])}">'
        f'{_escape(label["text"])}</span>'
        for label in labels
    )


def _render_event(entry: dict[str, Any]) -> str:
    mode = entry["mode"]
    action_id = _escape(entry["action_id"])
    node_id = _escape(entry["node_id"])
    actor_theme = _escape(entry["actor_theme"])
    time_label = _escape(entry["time_label"])
    meta = (
        '<div class="event-meta">'
        f'<span class="actor-wrap"><span class="actor-dot"></span>'
        f'<span class="actor-name">{_escape(entry["actor_name"])}</span></span>'
        f'<span class="channel-label">'
        f'{"人物气泡" if mode == "dialogue" else "主机记录"}</span>'
        f'<span class="action-ref">{action_id}</span>'
        "</div>"
    )
    labels = _render_labels(entry["labels"])
    if mode == "dialogue":
        content = (
            '<div class="speech-wrap">'
            f'<div class="speech-bubble">{_escape(entry["text"])}</div>'
            f'<div class="labels">{labels}</div>'
            "</div>"
        )
    else:
        content = (
            f'<p class="host-text">{_escape(entry["text"])}</p>'
            f'<div class="labels">{labels}</div>'
        )
    return (
        f'<article class="event-row" data-mode="{_escape(mode)}" '
        f'data-action-id="{action_id}" data-node-id="{node_id}" '
        f'data-time-label="{time_label}" data-actor-theme="{actor_theme}">'
        f"{meta}{content}</article>"
    )


def _render_time_group(group: dict[str, Any]) -> str:
    label = str(group["time_label"])
    day, separator, clock = label.partition(" ")
    if not separator:
        clock = label
        day = ""
    events = "".join(_render_event(entry) for entry in group["entries"])
    return (
        f'<section class="time-group" id="node-{_escape(group["node_id"])}" '
        f'data-node-id="{_escape(group["node_id"])}">'
        f'<div class="time-copy"><span class="time-day">{_escape(day)}</span>'
        f'<span class="time-clock">{_escape(clock)}</span></div>'
        '<div class="axis" aria-hidden="true"><span class="axis-dot"></span></div>'
        f'<div class="events">{events}</div></section>'
    )


def _render_outcomes(projection: dict[str, Any]) -> str:
    outcomes = projection["outcomes"]
    summary = projection["summary"]
    open_items = outcomes["open_items"]
    pending = outcomes["pending_human"]
    if open_items:
        open_html = "".join(
            '<li class="open-item">'
            f'<div class="outcome-heading"><p class="open-title">'
            f'{_escape(item["title"])}</p>'
            f'<span class="outcome-time">{_escape(item["time_label"])}</span></div>'
            f'<p class="open-summary">{_escape(item["summary"])}</p></li>'
            for item in open_items
        )
        open_section = f'<ul class="open-list">{open_html}</ul>'
    else:
        open_section = '<p class="empty-outcome">这次模拟没有遗留的开放事项。</p>'
    if pending:
        pending_html = "".join(
            '<div class="pending-box">'
            f'<p class="pending-question">{_escape(item["question"])}</p>'
            f'<p class="pending-context">{_escape(item["context"])}</p>'
            '<dl class="pending-grid">'
            f'<div><dt>为什么不能由 Agent 决定</dt><dd>'
            f'{_escape(item["why_not_agent"])}</dd></div>'
            f'<div><dt>模拟中的继续方式</dt><dd>'
            f'{_escape(item["simulation_default"])}</dd></div>'
            f'<div><dt>对后续的影响</dt><dd>'
            f'{_escape(item["impact"])}</dd></div>'
            "</dl></div>"
            for item in pending
        )
    else:
        pending_html = (
            '<p class="empty-outcome">这次模拟没有需要本人另行确认的事项。</p>'
        )
    return (
        '<section class="outcomes" id="outcomes" aria-labelledby="outcomes-title">'
        '<div><div class="outcome-heading"><h2 id="outcomes-title">运行后的成果</h2>'
        '<span class="outcome-caption">模拟已自动结束，现实决定仍留给本人</span></div>'
        '<div class="outcome-summary">'
        f'<div class="outcome-metric"><b>{summary["simulated_arrangements"]}</b>'
        '<span>模拟内形成的安排</span></div>'
        f'<div class="outcome-metric"><b>{summary["open_items"]}</b>'
        '<span>仍开放的模拟事项</span></div>'
        f'<div class="outcome-metric"><b>{summary["pending_human"]}</b>'
        '<span>待本人确认</span></div></div></div>'
        '<div class="outcome-section"><h3>仍开放的模拟事项</h3>'
        f"{open_section}</div>"
        '<div class="outcome-section"><h3>待本人确认</h3>'
        f"{pending_html}</div></section>"
    )


_REPLAY_SCRIPT = r"""
(() => {
  const button = document.getElementById("replay-timeline");
  const progress = document.getElementById("replay-progress");
  const rows = Array.from(document.querySelectorAll(".event-row"));
  const total = rows.length;
  const initialText = progress.textContent;
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let timer = null;
  let index = 0;
  let playing = false;

  function clearCurrent() {
    rows.forEach((row) => row.classList.remove("is-current"));
  }

  function resetReplay() {
    if (timer !== null) {
      window.clearInterval(timer);
      timer = null;
    }
    playing = false;
    index = 0;
    clearCurrent();
    rows.forEach((row) => row.classList.remove("is-visited"));
    document.body.classList.remove("is-replaying");
    button.classList.remove("is-playing");
    button.setAttribute("aria-pressed", "false");
    button.querySelector(".button-label").textContent = "重演时间线";
    progress.textContent = initialText;
  }

  function finishReplay() {
    if (timer !== null) {
      window.clearInterval(timer);
      timer = null;
    }
    playing = false;
    clearCurrent();
    document.body.classList.remove("is-replaying");
    button.classList.remove("is-playing");
    button.setAttribute("aria-pressed", "false");
    button.querySelector(".button-label").textContent = "再次重演";
    progress.textContent = `重演完成 · 共 ${total} 个行动`;
  }

  function advance() {
    clearCurrent();
    if (index >= total) {
      finishReplay();
      return;
    }
    const row = rows[index];
    row.classList.add("is-current", "is-visited");
    row.scrollIntoView({
      behavior: reducedMotion ? "auto" : "smooth",
      block: "center"
    });
    index += 1;
    progress.textContent = `${index} / ${total} · ${row.dataset.timeLabel || ""}`;
  }

  button.addEventListener("click", () => {
    if (playing) {
      resetReplay();
      return;
    }
    resetReplay();
    playing = true;
    document.body.classList.add("is-replaying");
    button.classList.add("is-playing");
    button.setAttribute("aria-pressed", "true");
    button.querySelector(".button-label").textContent = "停止重演";
    advance();
    timer = window.setInterval(advance, 1150);
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && playing) {
      resetReplay();
    }
  });
})();
"""


def render_timeline_html(projection: dict[str, Any]) -> str:
    if projection.get("schema") != VIEW_SCHEMA:
        raise UserTimelineError(
            "用户时间线投影格式无效",
            code="VIEW_SCHEMA_INVALID",
        )
    summary = projection["summary"]
    groups = projection["groups"]
    provenance = [
        f'<span class="provenance-chip primary">真实 {_escape(projection["model_id"])} 开发小样</span>',
        '<span class="provenance-chip">本机回放 · 未调用模型</span>',
        f'<span class="provenance-chip">{summary["simulated_hours"]} 个模拟小时</span>',
    ]
    if projection.get("review_same_model"):
        provenance.append(
            '<span class="provenance-chip">同模型二次复核</span>'
        )
    summary_items = [
        (summary["days"], "天自主生活"),
        (summary["actions"], "个时间线行动"),
        (summary["bubbles"], "条人物气泡"),
        (summary["pending_human"], "项待本人确认"),
    ]
    summary_html = "".join(
        f'<div class="summary-item"><span class="summary-value">{_escape(value)}</span>'
        f'<span class="summary-label">{_escape(label)}</span></div>'
        for value, label in summary_items
    )
    timeline_html = "".join(_render_time_group(group) for group in groups)
    return (
        "<!doctype html>\n"
        '<html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta http-equiv="Content-Security-Policy" '
        'content="default-src \'none\'; style-src \'unsafe-inline\'; '
        'script-src \'unsafe-inline\'; connect-src \'none\'; img-src \'none\'; '
        'object-src \'none\'; base-uri \'none\'; form-action \'none\'">'
        f"<title>{_escape(projection['title'])} · 完整模拟时间线</title>"
        f"<style>{_STYLE}</style></head><body>"
        '<header class="page-header"><div class="header-inner">'
        '<p class="eyebrow">关系试衣间 · 自主生活时间线</p>'
        f"<h1>{_escape(projection['title'])}</h1>"
        f'<p class="lede">{summary["days"]} 天自主模拟，'
        '从各自做计划、在共同空间相遇，到回应、调整和留下仍待确认的事项。'
        "全程一次启动，自动运行到结束。</p>"
        f'<div class="provenance">{"".join(provenance)}</div>'
        '</div></header><div class="summary-band"><div class="summary-grid">'
        f"{summary_html}</div></div><main>"
        '<div class="replay-dock"><div class="dock-copy">'
        '<span class="dock-title">完整时间线</span>'
        f'<span class="dock-progress" id="replay-progress" aria-live="polite">'
        f'共 {summary["actions"]} 个行动</span></div>'
        '<button type="button" class="replay-button" id="replay-timeline" '
        f'aria-pressed="false">{_PLAY_ICON}{_STOP_ICON}'
        '<span class="button-label">重演时间线</span></button></div>'
        f'<section class="timeline" aria-label="完整自主生活时间线">{timeline_html}</section>'
        f"{_render_outcomes(projection)}"
        '<footer class="page-footer">人物气泡来自 v28 已保存的真实开发小样；'
        "主机记录来自同一冻结时间线。模拟内的回应和安排不会自动成为现实承诺，"
        f"需要本人决定的事项已在运行结束后集中列出。运行标识：{_escape(projection['run_id'])}</footer>"
        f"</main><script>{_REPLAY_SCRIPT}</script></body></html>\n"
    )


def write_new_html(
    output: Path,
    html_text: str,
    *,
    confirmation: str | None,
) -> Path:
    if confirmation != EXPORT_CONFIRMATION:
        raise UserTimelineError(
            "生成用户时间线需要明确确认标记",
            code="EXPORT_CONFIRMATION_REQUIRED",
        )
    path = Path(output).expanduser().resolve()
    if _inside_repository(path):
        raise UserTimelineError(
            "含真实明文的时间线页面必须写入仓库外",
            code="EXPORT_INSIDE_REPOSITORY",
        )
    if path.suffix.lower() not in {".html", ".htm"}:
        raise UserTimelineError(
            "时间线输出必须为 .html 文件",
            code="EXPORT_SUFFIX_INVALID",
        )
    encoded = html_text.encode("utf-8")
    if not 0 < len(encoded) <= MAX_HTML_BYTES:
        raise UserTimelineError(
            "时间线页面大小无效",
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
        raise FileExistsError("时间线输出已存在，不覆盖") from None
    except OSError:
        raise UserTimelineError(
            "时间线页面无法写入",
            code="EXPORT_WRITE_FAILED",
        ) from None
    finally:
        if descriptor is not None:
            os.close(descriptor)
    return path


def export_user_timeline(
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
    projection = build_public_timeline(record, payload)
    html_text = render_timeline_html(projection)
    path = write_new_html(output, html_text, confirmation=confirmation)
    if vault.sha256() != vault_hash_before:
        raise UserTimelineError(
            "证据库在生成页面期间发生变化",
            code="EVIDENCE_CHANGED",
        )
    encoded = path.read_bytes()
    return {
        "ok": True,
        "output": str(path),
        "bytes": len(encoded),
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "run_id": projection["run_id"],
        "nodes": projection["summary"]["nodes"],
        "actions": projection["summary"]["actions"],
        "bubbles": projection["summary"]["bubbles"],
        "host_records": projection["summary"]["host_records"],
        "open_items": projection["summary"]["open_items"],
        "pending_human": projection["summary"]["pending_human"],
        "vault_unchanged": True,
        "model_replay_calls": 0,
        "plaintext_exported": True,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v28 完整用户时间线本机只读回放"
    )
    parser.add_argument("--vault", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--freeze", type=Path, default=FREEZE_PATH)
    parser.add_argument("--confirmation")
    args = parser.parse_args(argv)
    try:
        result = export_user_timeline(
            args.vault,
            args.output,
            confirmation=args.confirmation,
            freeze_path=args.freeze,
        )
    except FileExistsError:
        print(json.dumps({"ok": False, "code": "OUTPUT_EXISTS"}))
        return 2
    except (
        UserTimelineError,
        EvidenceVaultError,
        timeline.TimelinePresentationError,
        v28_runner.DevelopmentError,
    ) as error:
        print(
            json.dumps(
                {
                    "ok": False,
                    "code": getattr(error, "code", "VIEW_FAILED"),
                },
                ensure_ascii=False,
            )
        )
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "EXPORT_CONFIRMATION",
    "FREEZE_PATH",
    "MAX_HTML_BYTES",
    "VIEW_SCHEMA",
    "UserTimelineError",
    "build_public_timeline",
    "export_user_timeline",
    "main",
    "render_timeline_html",
    "write_new_html",
]
