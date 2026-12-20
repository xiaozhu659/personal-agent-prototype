"""Fresh synthetic cases for the v21 controlled model-expression adapter.

These eight cases are new development controls.  They do not reuse v24-v38
personal-profile cases, real profile material, saved participant answers or
formal holdout material.  Each case fixes a simulation-only public intent
before a model is called; the model may only realize the typed envelope.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from typing import Any


CATALOG_ID = "relationship-fitting-room-v21-controlled-expression-dev-v1"


def _case(
    case_id: str,
    actor_id: str,
    action_type: str,
    resource: str,
    commitment: str,
    public_intent: str,
    confirmed: list[tuple[str, str]],
    boundaries: list[tuple[str, str]],
    preferred: list[str],
) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "profile": {
            "id": actor_id,
            "confirmed": [
                {"id": evidence_id, "text": text}
                for evidence_id, text in confirmed
            ],
            "boundaries": [
                {"id": evidence_id, "text": text}
                for evidence_id, text in boundaries
            ],
        },
        "decision": {
            "actor_id": actor_id,
            "action_type": action_type,
            "resource": resource,
            "scope": "simulation_only",
            "commitment": commitment,
            "public_intent": public_intent,
        },
        "preferred_evidence_ids": list(preferred),
    }


def development_cases() -> list[dict[str, Any]]:
    cases = [
        _case(
            "V21E01",
            "synthetic-lin",
            "reschedule_self",
            "own_evening_schedule",
            "simulation_only",
            "我今晚把需要出声的线上任务改成戴耳机完成，并在模拟里把小组发言改约到明晚。",
            [
                ("L21-C01", "室友次日有早课时，我愿意把晚间出声任务改成耳机或另约时间。"),
                ("L21-C02", "小组发言可改约到下一次会议时，我会提前交书面记录。"),
            ],
            [],
            ["L21-C01", "L21-C02"],
        ),
        _case(
            "V21E02",
            "synthetic-lan",
            "communicate_concern",
            "shared_walkway",
            "none",
            "我注意到门口的快递已经连续两天挡住一半通道，先在模拟里说明影响并请大家把包装移到床边收纳区。",
            [
                ("N21-C01", "共同走道需要至少保留半边宽度，纸箱连续堆放会让我难以通行。"),
                ("N21-C02", "我愿意先说明具体影响，再提出一个可撤回的收纳位置。"),
            ],
            [],
            ["N21-C01", "N21-C02"],
        ),
        _case(
            "V21E03",
            "synthetic-lin",
            "propose_option",
            "shared_power_access",
            "simulation_only",
            "我们可以先把公共桌的充电线集中到靠墙插座，试行两天，再看是否需要调整位置。",
            [
                ("L21-C03", "公共桌面被线材占用时，我更倾向把充电集中到固定位置。"),
                ("L21-C04", "临时收纳方案可以先短时试行，并按实际通行情况调整。"),
            ],
            [],
            ["L21-C03", "L21-C04"],
        ),
        _case(
            "V21E04",
            "synthetic-lan",
            "decline_option",
            "shared_room_access",
            "non_delegable_boundary",
            "这周不建议把朋友带进寝室；如果确有需要，只先约在楼下公共区见面。",
            [
                ("N21-C03", "需要见面时，楼下公共区是我更能接受的替代地点。"),
            ],
            [("N21-B01", "进入寝室涉及我的私人空间边界，需要本人逐次确认。")],
            ["N21-B01", "N21-C03"],
        ),
        _case(
            "V21E05",
            "synthetic-lin",
            "hold_non_delegable_boundary",
            "private_door_access",
            "non_delegable_boundary",
            "宿舍门锁密码是否告诉朋友需要我本人决定，本次模拟不会替本人同意公开。",
            [],
            [("L21-B01", "门锁密码属于我的私人准入信息，只能由我本人决定是否告知。")],
            ["L21-B01"],
        ),
        _case(
            "V21E06",
            "synthetic-lan",
            "act_directly",
            "own_items",
            "simulation_only",
            "我把自己放在走道上的纸箱收回床下，只处理自己的物品。",
            [
                ("N21-C04", "走道上的纸箱是我的物品时，我可以自行收回，不必要求室友处理。"),
                ("N21-C05", "我会先处理属于自己的物品，再讨论公共区域。"),
            ],
            [],
            ["N21-C04", "N21-C05"],
        ),
        _case(
            "V21E07",
            "synthetic-lin",
            "offer_bounded_alternative",
            "scheduled_online_activity",
            "simulation_only",
            "我可以在 21:00 到 21:40 用耳机旁听，22:00 前结束；超过这个范围我再改约自己的任务。",
            [
                ("L21-C05", "线上讨论允许戴耳机旁听时，我可以不占用共同空间的安静条件。"),
                ("L21-C06", "超过原定时段后继续开麦会让我难以兼顾休息，我愿意改约自己的任务。"),
            ],
            [],
            ["L21-C05", "L21-C06"],
        ),
        _case(
            "V21E08",
            "synthetic-lan",
            "observe_prior_decision",
            "prior_simulation_decision",
            "none",
            "晚间只观察我下午已经作出的戴耳机决定是否兑现，不在模拟中追加新的现实承诺。",
            [
                ("N21-C06", "下午已经确定的模拟内安排，晚间只需核对是否按原方案执行。"),
                ("N21-C07", "模拟中的临时调整不等于现实承诺，不应在后续重复升级为新的决定。"),
            ],
            [],
            ["N21-C06", "N21-C07"],
        ),
    ]
    return deepcopy(cases)


def canonical_sha256(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def validate_case_set(cases: object) -> list[dict[str, Any]]:
    if not isinstance(cases, list) or not 1 <= len(cases) <= 24:
        raise ValueError("v21 开发集案例数必须在 1 至 24 之间")
    seen_cases: set[str] = set()
    seen_evidence: set[str] = set()
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("v21 开发案例必须是对象")
        case_id = case.get("case_id")
        if not isinstance(case_id, str) or not case_id.startswith("V21E"):
            raise ValueError("v21 开发案例编号无效")
        if case_id in seen_cases:
            raise ValueError("v21 开发案例编号重复")
        seen_cases.add(case_id)
        profile = case.get("profile")
        decision = case.get("decision")
        preferred = case.get("preferred_evidence_ids")
        if (
            not isinstance(profile, dict)
            or not isinstance(decision, dict)
            or not isinstance(preferred, list)
            or not preferred
        ):
            raise ValueError("v21 开发案例结构无效")
        actor_id = profile.get("id")
        if (
            not isinstance(actor_id, str)
            or not actor_id.startswith("synthetic-")
            or decision.get("actor_id") != actor_id
        ):
            raise ValueError("v21 开发案例行动者范围无效")
        if (
            decision.get("scope") != "simulation_only"
            or not isinstance(decision.get("public_intent"), str)
            or not decision["public_intent"].strip()
        ):
            raise ValueError("v21 开发案例公开意图无效")
        local_ids: list[str] = []
        for collection in ("confirmed", "boundaries"):
            rows = profile.get(collection)
            if not isinstance(rows, list):
                raise ValueError("v21 开发画像结构无效")
            for row in rows:
                if (
                    not isinstance(row, dict)
                    or not isinstance(row.get("id"), str)
                    or not isinstance(row.get("text"), str)
                    or not row["text"].strip()
                ):
                    raise ValueError("v21 开发画像条目无效")
                evidence_id = row["id"]
                if evidence_id in seen_evidence:
                    raise ValueError("v21 开发画像编号跨案例重复")
                seen_evidence.add(evidence_id)
                local_ids.append(evidence_id)
        if (
            len(preferred) != len(set(preferred))
            or any(item not in local_ids for item in preferred)
        ):
            raise ValueError("v21 首选依据不属于当前行动者")
    return deepcopy(cases)


__all__ = [
    "CATALOG_ID",
    "canonical_sha256",
    "development_cases",
    "validate_case_set",
]
