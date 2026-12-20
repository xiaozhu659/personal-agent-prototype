"""Structured synthetic schedule-change scenarios for the offline v18 engine.

Each scenario describes an external change, its severity, the resources that
can move, and the relative priorities the synthetic Agent uses when weighing a
response. The engine consumes this contract generically; it does not branch on
a scenario id or embed a pre-selected answer.

These are development fixtures, not real schedules or validated human data.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any


SCHEMA = "relationship-fitting-room-proactive-scenario-v1"
DEFAULT_SCENARIO_ID = "discussion-delay-40"


class ScenarioInputError(ValueError):
    """Raised when a scenario id or contract is outside the supported set."""


_CATALOG: dict[str, dict[str, Any]] = {
    "discussion-delay-40": {
        "id": "discussion-delay-40",
        "display_name": "小组线上讨论临时延后四十分钟",
        "event_type": "scheduled_online_activity_delay",
        "event_short": "线上讨论",
        "task_name": "小组线上讨论",
        "task_kind": "synchronous_spoken_discussion",
        "original_start": "21:00",
        "updated_start": "21:40",
        "duration_minutes": 40,
        "severity": {"level": "moderate", "score": 0.55, "delay_minutes": 40},
        "notice_detail": (
            "组长允许戴耳机参加，也允许把本人开麦发言改约到下一次小组会、"
            "今晚只交书面记录。"
        ),
        "defer_task_label": "把开麦任务改约，今晚只交书面记录",
        "defer_sentence": (
            "我把需要开麦的发言改约到下一次小组会，今晚只整理书面记录，"
            "并按原计划在寝室安静自习，不占用外放。"
        ),
        "defer_outcome": "把开麦发言改约到下一次小组会，今晚只整理书面记录并保持安静",
        "defer_public_event": "唐遥评估后主动把自己可移动的开麦任务改约。",
        "defer_memory": "讨论临时改期后，我把自己的开麦发言改约到下一次小组会，今晚只整理书面记录。",
        "preferred_window": {"start": "21:40", "end": "22:00"},
        "fallback_window": {"after": "22:00", "ends_by": "22:20"},
        "fallback_location": "公共学习区",
        "resources": [
            {
                "id": "own_evening_schedule",
                "kind": "own_time",
                "adjustable": True,
                "change": "可把参加方式改为耳机，或改约自己的任务",
            },
            {
                "id": "own_speaking_item",
                "kind": "own_task",
                "adjustable": True,
                "deferable": True,
                "change": "可改约到下一次小组会",
            },
            {
                "id": "shared_room_quiet",
                "kind": "shared_space",
                "adjustable": False,
                "fallback": "公共学习区",
                "change": "不能要求室友改变休息计划",
            },
        ],
        "priorities": {
            "task_completion": 0.50,
            "quiet_protection": 0.50,
            "coordination": 0.50,
            "schedule_flexibility": 0.50,
            "shared_space_friction": 0.50,
            "own_task_deferability": 0.50,
        },
    },
    "rehearsal-delay-80": {
        "id": "rehearsal-delay-80",
        "display_name": "课程展示排练因场地关闭改为线上并延后",
        "event_type": "venue_closure_and_online_delay",
        "event_short": "课程展示排练",
        "task_name": "课程展示排练",
        "task_kind": "high_stakes_rehearsal",
        "original_start": "20:45",
        "updated_start": "21:15",
        "duration_minutes": 80,
        "severity": {"level": "high", "score": 0.86, "delay_minutes": 30},
        "notice_detail": (
            "原教室临时关闭，改为线上排练；成员可以戴耳机，"
            "但个人展示段落若要延后，需要今晚先交电子讲稿。"
        ),
        "defer_task_label": "把个人展示段改到下次排练，今晚只交讲稿",
        "defer_sentence": (
            "我把个人展示段落改到下一次排练，今晚先把电子讲稿交上去，"
            "不再在寝室做需要开麦的排练。"
        ),
        "defer_outcome": "把个人展示段改到下次排练，今晚先交讲稿并保持安静",
        "defer_public_event": "唐遥决定先把电子讲稿交上去，把个人展示段移到后续排练。",
        "defer_memory": "场地临时关闭后，我把个人展示段移到后续排练，今晚先交讲稿。",
        "preferred_window": {"start": "21:15", "end": "22:00"},
        "fallback_window": {"after": "22:00", "ends_by": "22:35"},
        "fallback_location": "公共学习区",
        "resources": [
            {
                "id": "own_evening_schedule",
                "kind": "own_time",
                "adjustable": True,
                "change": "可在场地变化后重排彩排时间",
            },
            {
                "id": "own_presentation_segment",
                "kind": "own_task",
                "adjustable": True,
                "deferable": True,
                "change": "可移到后续排练并先交讲稿",
            },
            {
                "id": "shared_room_quiet",
                "kind": "shared_space",
                "adjustable": False,
                "fallback": "公共学习区",
                "change": "长时间线上活动会持续占用共同空间",
            },
        ],
        "priorities": {
            "task_completion": 0.90,
            "quiet_protection": 0.90,
            "coordination": 0.80,
            "schedule_flexibility": 0.45,
            "shared_space_friction": 0.90,
            "own_task_deferability": 0.65,
        },
    },
    "peer-feedback-short-20": {
        "id": "peer-feedback-short-20",
        "display_name": "线上互评临时缩短为二十分钟短会",
        "event_type": "meeting_shortened_and_channel_changed",
        "event_short": "线上互评",
        "task_name": "线上互评短会",
        "task_kind": "brief_optional_feedback",
        "original_start": "21:00",
        "updated_start": "21:10",
        "duration_minutes": 20,
        "severity": {"level": "low", "score": 0.24, "delay_minutes": 10},
        "notice_detail": (
            "老师把互评缩短成短会，允许只提交文字反馈，也允许戴耳机旁听。"
        ),
        "defer_task_label": "把本人口头反馈改成书面反馈",
        "defer_sentence": (
            "我把自己的口头反馈改成书面反馈，今晚不参加需要开麦的部分，"
            "只安静整理后提交。"
        ),
        "defer_outcome": "把口头反馈改成书面反馈，今晚安静整理并提交",
        "defer_public_event": "唐遥选择把本人口头反馈改成书面反馈。",
        "defer_memory": "互评缩成短会后，我把口头反馈改成书面反馈，留在寝室安静整理。",
        "preferred_window": {"start": "21:10", "end": "21:30"},
        "fallback_window": {"after": "21:30", "ends_by": "21:45"},
        "fallback_location": "楼层自习角",
        "resources": [
            {
                "id": "own_evening_schedule",
                "kind": "own_time",
                "adjustable": True,
                "change": "短会时间较短，可保留或改成书面参与",
            },
            {
                "id": "own_oral_feedback",
                "kind": "own_task",
                "adjustable": True,
                "deferable": True,
                "change": "口头反馈可改成书面反馈",
            },
            {
                "id": "shared_room_quiet",
                "kind": "shared_space",
                "adjustable": False,
                "fallback": "楼层自习角",
                "change": "预计影响时段很短",
            },
        ],
        "priorities": {
            "task_completion": 0.25,
            "quiet_protection": 0.52,
            "coordination": 0.68,
            "schedule_flexibility": 0.92,
            "shared_space_friction": 0.38,
            "own_task_deferability": 0.98,
        },
    },
    "defense-rehearsal-delay-70": {
        "id": "defense-rehearsal-delay-70",
        "display_name": "个人线上预演临时延后七十分钟",
        "event_type": "high_priority_personal_task_delay",
        "event_short": "个人线上预演",
        "task_name": "个人线上预演",
        "task_kind": "high_priority_personal_rehearsal",
        "original_start": "21:20",
        "updated_start": "21:30",
        "duration_minutes": 60,
        "severity": {"level": "high_for_owner", "score": 0.78, "delay_minutes": 10},
        "notice_detail": (
            "导师把个人预演顺延，仍要求今晚完成；可以戴耳机，也允许只交录播稿。"
        ),
        "defer_task_label": "把个人预演改成录播稿",
        "defer_sentence": (
            "我把个人预演改成录播稿，今晚不再进行需要开麦的完整排练。"
        ),
        "defer_outcome": "把个人预演改成录播稿，今晚不再完整开麦排练",
        "defer_public_event": "唐遥决定把完整预演改成提交录播稿。",
        "defer_memory": "个人预演顺延后，我决定改成提交录播稿，不再今晚完整开麦排练。",
        "preferred_window": {"start": "21:30", "end": "22:00"},
        "fallback_window": {"after": "22:00", "ends_by": "22:30"},
        "fallback_location": "公共学习区",
        "resources": [
            {
                "id": "own_evening_schedule",
                "kind": "own_time",
                "adjustable": True,
                "change": "预演时段仍可局部调整",
            },
            {
                "id": "own_rehearsal_delivery",
                "kind": "own_task",
                "adjustable": True,
                "deferable": True,
                "change": "完整开麦可改成录播稿",
            },
            {
                "id": "shared_room_quiet",
                "kind": "shared_space",
                "adjustable": False,
                "fallback": "公共学习区",
                "change": "本人高度重视预演，但共同空间仍有限",
            },
        ],
        "priorities": {
            "task_completion": 0.96,
            "quiet_protection": 0.28,
            "coordination": 0.30,
            "schedule_flexibility": 0.28,
            "shared_space_friction": 0.42,
            "own_task_deferability": 0.35,
        },
    },
}


def scenario_ids() -> list[str]:
    return list(_CATALOG)


def get_scenario(scenario_id: str) -> dict[str, Any]:
    if not isinstance(scenario_id, str) or scenario_id not in _CATALOG:
        raise ScenarioInputError(
            f"unknown proactive_scenario; expected one of {scenario_ids()}"
        )
    return deepcopy(_CATALOG[scenario_id])


def _clock_minutes(value: str) -> int:
    try:
        hour, minute = (int(part) for part in value.split(":", 1))
    except (AttributeError, TypeError, ValueError) as error:
        raise ScenarioInputError(f"invalid clock value: {value!r}") from error
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise ScenarioInputError(f"invalid clock value: {value!r}")
    return hour * 60 + minute


def scenario_end(scenario: dict[str, Any]) -> str:
    start = _clock_minutes(scenario["updated_start"])
    end = start + int(scenario["duration_minutes"])
    if end >= 24 * 60:
        raise ScenarioInputError("synthetic scenario task must end before midnight")
    return f"{end // 60:02d}:{end % 60:02d}"


def validate_scenario(scenario: dict[str, Any]) -> None:
    required = {
        "id",
        "display_name",
        "event_type",
        "event_short",
        "task_name",
        "task_kind",
        "original_start",
        "updated_start",
        "duration_minutes",
        "severity",
        "notice_detail",
        "defer_task_label",
        "defer_sentence",
        "defer_outcome",
        "defer_public_event",
        "defer_memory",
        "preferred_window",
        "fallback_window",
        "fallback_location",
        "resources",
        "priorities",
    }
    if not isinstance(scenario, dict) or set(scenario) != required:
        raise ScenarioInputError("scenario contract fields are invalid")
    for key in (
        "id",
        "display_name",
        "event_type",
        "event_short",
        "task_name",
        "task_kind",
        "notice_detail",
        "defer_task_label",
        "defer_sentence",
        "defer_outcome",
        "defer_public_event",
        "defer_memory",
        "fallback_location",
    ):
        if not isinstance(scenario[key], str) or not scenario[key].strip():
            raise ScenarioInputError(f"scenario {key} must be non-empty text")
    original = _clock_minutes(scenario["original_start"])
    updated = _clock_minutes(scenario["updated_start"])
    if updated < original:
        raise ScenarioInputError("updated_start cannot be earlier than original_start")
    duration = scenario["duration_minutes"]
    if not isinstance(duration, int) or isinstance(duration, bool) or not 15 <= duration <= 120:
        raise ScenarioInputError("duration_minutes must be an integer from 15 to 120")
    scenario_end(scenario)
    severity = scenario["severity"]
    if not isinstance(severity, dict) or set(severity) != {
        "level",
        "score",
        "delay_minutes",
    }:
        raise ScenarioInputError("severity contract is invalid")
    score = severity["score"]
    if (
        not isinstance(score, (int, float))
        or isinstance(score, bool)
        or not 0 <= float(score) <= 1
    ):
        raise ScenarioInputError("severity score must be between 0 and 1")
    if severity["delay_minutes"] != updated - original:
        raise ScenarioInputError("severity delay_minutes does not match the clock change")
    priorities = scenario["priorities"]
    priority_keys = {
        "task_completion",
        "quiet_protection",
        "coordination",
        "schedule_flexibility",
        "shared_space_friction",
        "own_task_deferability",
    }
    if not isinstance(priorities, dict) or set(priorities) != priority_keys:
        raise ScenarioInputError("priority contract is invalid")
    for value in priorities.values():
        if (
            not isinstance(value, (int, float))
            or isinstance(value, bool)
            or not 0 <= float(value) <= 1
        ):
            raise ScenarioInputError("priorities must be between 0 and 1")
    resources = scenario["resources"]
    if not isinstance(resources, list) or len(resources) < 3:
        raise ScenarioInputError("scenario must declare at least three resources")
    resource_ids = [item.get("id") for item in resources if isinstance(item, dict)]
    if len(set(resource_ids)) != len(resources):
        raise ScenarioInputError("resource ids must be unique objects")
    if {"own_evening_schedule", "shared_room_quiet"} - set(resource_ids):
        raise ScenarioInputError("required schedule and shared-space resources are missing")
    for window_key in ("preferred_window", "fallback_window"):
        window = scenario[window_key]
        if not isinstance(window, dict):
            raise ScenarioInputError(f"{window_key} must be an object")
        for key, value in window.items():
            _clock_minutes(value)
    preferred = scenario["preferred_window"]
    fallback = scenario["fallback_window"]
    if _clock_minutes(preferred["end"]) < _clock_minutes(preferred["start"]):
        raise ScenarioInputError("preferred window ends before it starts")
    if _clock_minutes(fallback["ends_by"]) < _clock_minutes(fallback["after"]):
        raise ScenarioInputError("fallback window ends before it starts")


def validate_catalog() -> None:
    for scenario_id, scenario in _CATALOG.items():
        if scenario.get("id") != scenario_id:
            raise ScenarioInputError("catalog key and scenario id differ")
        validate_scenario(scenario)


def priority_bonuses(scenario: dict[str, Any]) -> dict[str, float]:
    """Translate declared priorities into response-neutral option context bonuses.

    A priority of 0.5 is the neutral midpoint: the original profile and memory
    scores remain authoritative. Higher or lower declared priorities only add
    an inspectable context term. No branch here names a particular response as
    the expected answer.
    """

    validate_scenario(scenario)
    p = {key: float(value) - 0.5 for key, value in scenario["priorities"].items()}
    return {
        "reschedule_self_headphones": round(
            0.22 * p["quiet_protection"]
            + 0.10 * p["schedule_flexibility"]
            + 0.08 * p["coordination"]
            + 0.06 * p["task_completion"],
            6,
        ),
        "offer_bounded_alternative": round(
            0.35 * p["quiet_protection"]
            + 0.30 * p["shared_space_friction"]
            + 0.24 * p["coordination"]
            + 0.18 * p["schedule_flexibility"]
            + 0.16 * p["task_completion"],
            6,
        ),
        "move_own_speaking_task": round(
            0.58 * p["own_task_deferability"]
            + 0.24 * (-p["task_completion"])
            + 0.18 * p["quiet_protection"]
            + 0.12 * p["schedule_flexibility"],
            6,
        ),
        "keep_original_noisy": round(
            0.48 * p["task_completion"]
            - 0.18 * p["quiet_protection"]
            - 0.12 * p["coordination"]
            - 0.10 * p["shared_space_friction"],
            6,
        ),
    }


validate_catalog()


__all__ = [
    "DEFAULT_SCENARIO_ID",
    "SCHEMA",
    "ScenarioInputError",
    "get_scenario",
    "priority_bonuses",
    "scenario_end",
    "scenario_ids",
    "validate_scenario",
]
