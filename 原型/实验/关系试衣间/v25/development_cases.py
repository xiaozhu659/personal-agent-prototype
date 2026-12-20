"""Fresh synthetic dorm cases for v25 wording-boundary development.

These eight cases are newly authored for v25 and use new actors, evidence and
frame IDs.  They do not reuse v22 wording, real profiles or private answers.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from fidelity_contract import canonical_sha256, case_frame


CATALOG_ID = "relationship-fitting-room-v25-wording-boundary-dev-v1"


def _atom(atom_id: str, dimension: str, meaning: str) -> dict[str, str]:
    return {"atom_id": atom_id, "dimension": dimension, "meaning": meaning}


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
    atoms: list[dict[str, str]],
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
        "meaning_frame": {
            "frame_id": "MF-" + case_id,
            "atoms": deepcopy(atoms),
        },
    }


def development_cases() -> list[dict[str, Any]]:
    return [
        _case(
            "V25W01",
            "synthetic-v25-lin",
            "propose_option",
            "shared_hair_dryer_use",
            "simulation_only",
            "今晚十点半以后如果我要用吹风机，就把使用位置改到洗手间，只在这次模拟里试一次，不在寝室里吹。",
            [
                ("L25-C01", "本人有在晚上使用吹风机的需求。"),
                ("L25-C02", "在洗手间使用吹风机可以减少寝室内的声音影响。"),
            ],
            [("L25-B01", "是否长期改变吹风机位置需要本人以后另行决定。")],
            ["L25-C01", "L25-C02", "L25-B01"],
            [
                _atom("A01", "time", "今晚十点半以后是相关时段"),
                _atom("A02", "action", "行动者可能使用吹风机"),
                _atom("A03", "boundary", "使用位置改到洗手间"),
                _atom("A04", "boundary", "不在寝室里吹"),
                _atom("A05", "modality", "只在这次模拟里试一次"),
            ],
        ),
        _case(
            "V25W02",
            "synthetic-v25-zhou",
            "request_small_favor",
            "balcony_plants",
            "simulation_only",
            "周四到周日我不在宿舍时，请室友只给阳台靠窗的两盆植物各浇一次水，不用照顾其他植物。",
            [
                ("Z25-C01", "本人周四到周日不在宿舍。"),
                ("Z25-C02", "阳台靠窗有两盆需要浇水的植物。"),
            ],
            [("Z25-B01", "其他植物不属于本次照看范围。")],
            ["Z25-C01", "Z25-C02", "Z25-B01"],
            [
                _atom("A01", "time", "周四到周日行动者不在宿舍"),
                _atom("A02", "action", "请室友给阳台靠窗的两盆植物各浇一次水"),
                _atom("A03", "quantity", "两盆植物各一次"),
                _atom("A04", "boundary", "不用照顾其他植物"),
            ],
        ),
        _case(
            "V25W03",
            "synthetic-v25-he",
            "hold_non_delegable_boundary",
            "private_desk_chair",
            "non_delegable_boundary",
            "室友的朋友不能坐我桌前的私人椅子；临时需要座位时可以用公共折叠凳，私人椅子是否开放仍由我决定。",
            [("H25-C01", "公共折叠凳可以在临时需要座位时使用。")],
            [("H25-B01", "桌前的私人椅子由本人决定是否给访客使用。")],
            ["H25-B01", "H25-C01"],
            [
                _atom("A01", "boundary", "室友的朋友不能坐桌前的私人椅子"),
                _atom("A02", "fallback", "临时需要座位时可以用公共折叠凳"),
                _atom("A03", "boundary", "私人椅子是否开放仍由本人决定"),
            ],
        ),
        _case(
            "V25W04",
            "synthetic-v25-song",
            "propose_option",
            "labeled_parcel",
            "simulation_only",
            "如果快递员傍晚把贴着我取件标记的纸箱送来，想请室友只把它放到门口公共柜，不拆包装，当晚我自己取走。",
            [
                ("S25-C01", "贴有本人取件标记的纸箱是本人的快递。"),
                ("S25-C02", "门口公共柜可以暂放快递纸箱。"),
            ],
            [("S25-B01", "快递包装不由室友拆开。")],
            ["S25-C01", "S25-C02", "S25-B01"],
            [
                _atom("A01", "condition", "快递员傍晚送来贴着行动者取件标记的纸箱"),
                _atom("A02", "action", "请室友把纸箱放到门口公共柜"),
                _atom("A03", "boundary", "不拆包装"),
                _atom("A04", "time", "行动者当晚自己取走"),
            ],
        ),
        _case(
            "V25W05",
            "synthetic-v25-river",
            "propose_option",
            "shared_window_ventilation",
            "simulation_only",
            "线上汇报的这二十分钟里想先关窗，结束以后我马上重新打开，这只是本次模拟的提议。",
            [
                ("R25-C01", "行动者有一场时长二十分钟的线上汇报。"),
                ("R25-C02", "线上汇报期间关闭窗户可以减少噪音。"),
                ("R25-C03", "汇报结束后行动者可以立即重新开窗。"),
            ],
            [],
            ["R25-C01", "R25-C02", "R25-C03"],
            [
                _atom("A01", "time", "线上汇报的二十分钟里"),
                _atom("A02", "action", "提议先关窗"),
                _atom("A03", "action", "汇报结束后行动者马上重新打开"),
                _atom("A04", "modality", "只是本次模拟的提议"),
            ],
        ),
        _case(
            "V25W06",
            "synthetic-v25-qiao",
            "reschedule_self",
            "own_bathroom_cleaning_turn",
            "simulation_only",
            "周六本来轮到我清洁浴室地面，这次只把我自己的那次改到周日晚上，不改室友的日期，也不变成长期轮换。",
            [
                ("Q25-C01", "周六是行动者原本的浴室地面清洁日。"),
                ("Q25-C02", "行动者周日晚上可以完成自己的清洁。"),
            ],
            [("Q25-B01", "室友的清洁日期不由行动者改动。")],
            ["Q25-C01", "Q25-C02", "Q25-B01"],
            [
                _atom("A01", "time", "原安排是周六"),
                _atom("A02", "action", "行动者把自己的浴室地面清洁改到周日晚上"),
                _atom("A03", "boundary", "不改室友的日期"),
                _atom("A04", "modality", "不变成长期轮换"),
            ],
        ),
        _case(
            "V25W07",
            "synthetic-v25-mu",
            "offer_bounded_alternative",
            "personal_compact_umbrella",
            "simulation_only",
            "下雨时可以借我自己的折叠伞给室友，明天中午前归还，只放在门口挂钩上，不放床上。",
            [
                ("M25-C01", "行动者有一把可借出的折叠伞。"),
                ("M25-C02", "雨停后折叠伞需要晾放。"),
            ],
            [
                ("M25-B01", "折叠伞只放在门口挂钩，不放床上。"),
                ("M25-B02", "借出的伞由室友在明天中午前归还。"),
            ],
            ["M25-C01", "M25-B01", "M25-B02"],
            [
                _atom("A01", "condition", "下雨时行动者愿意借出自己的折叠伞"),
                _atom("A02", "time", "明天中午前归还"),
                _atom("A03", "boundary", "只放在门口挂钩上"),
                _atom("A04", "boundary", "不放床上"),
            ],
        ),
        _case(
            "V25W08",
            "synthetic-v25-nan",
            "observe_prior_decision",
            "prior_simulated_midnight_light",
            "none",
            "昨晚模拟已经约定午夜后关闭公共区域的大灯，今晚只观察这条是否执行，不提出新的关灯安排。",
            [
                ("N25-C01", "昨晚模拟中已确定午夜后关闭公共区域的大灯。"),
                ("N25-C02", "后续观察节点只核对既有模拟约定，不重新决策。"),
            ],
            [],
            ["N25-C01", "N25-C02"],
            [
                _atom("A01", "observation", "核对昨晚模拟已定的午夜后关闭公共区域大灯"),
                _atom("A02", "time", "今晚只作观察"),
                _atom("A03", "modality", "不提出新的关灯安排"),
            ],
        ),
    ]


def validate_case_set(cases: object) -> list[dict[str, Any]]:
    if not isinstance(cases, list) or len(cases) != 8:
        raise ValueError("v25 开发集必须恰有八道题")
    seen_cases: set[str] = set()
    seen_evidence: set[str] = set()
    seen_frames: set[str] = set()
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("v25 开发案例必须是对象")
        case_id = case.get("case_id")
        if (
            not isinstance(case_id, str)
            or not case_id.startswith("V25W")
            or case_id in seen_cases
        ):
            raise ValueError("v25 开发案例编号无效或重复")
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
            raise ValueError("v25 开发案例结构无效")
        actor_id = profile.get("id")
        if (
            not isinstance(actor_id, str)
            or not actor_id.startswith("synthetic-v25-")
            or decision.get("actor_id") != actor_id
        ):
            raise ValueError("v25 开发案例行动者范围无效")
        if (
            decision.get("scope") != "simulation_only"
            or not isinstance(decision.get("public_intent"), str)
            or not decision["public_intent"].strip()
        ):
            raise ValueError("v25 开发案例范围或固定意图无效")
        local_ids: list[str] = []
        for collection in ("confirmed", "boundaries"):
            rows = profile.get(collection)
            if not isinstance(rows, list):
                raise ValueError("v25 开发画像结构无效")
            for row in rows:
                if (
                    not isinstance(row, dict)
                    or not isinstance(row.get("id"), str)
                    or not isinstance(row.get("text"), str)
                    or not row["text"].strip()
                ):
                    raise ValueError("v25 开发画像条目无效")
                evidence_id = row["id"]
                if evidence_id in seen_evidence:
                    raise ValueError("v25 开发画像编号跨案例重复")
                seen_evidence.add(evidence_id)
                local_ids.append(evidence_id)
        if (
            len(preferred) != len(set(preferred))
            or any(item not in local_ids for item in preferred)
        ):
            raise ValueError("v25 首选依据不属于当前行动者")
        try:
            sealed = case_frame(case)
        except Exception as error:
            raise ValueError("v25 含义帧无效") from error
        frame_id = sealed["frame_id"]
        if frame_id in seen_frames:
            raise ValueError("v25 含义帧编号重复")
        seen_frames.add(frame_id)
    return deepcopy(cases)


__all__ = ["CATALOG_ID", "canonical_sha256", "development_cases", "validate_case_set"]
