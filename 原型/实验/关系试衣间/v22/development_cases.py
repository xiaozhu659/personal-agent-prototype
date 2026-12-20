"""Fresh synthetic dorm cases for v22 free-wording fidelity development.

The eight controls are newly written for v22 and do not reuse v21, personal
Agent v24-v38 or real-profile material.  Each case contains a mechanism-fixed
decision plus a normalized meaning frame.  Expected paraphrases live only in
the offline fixture module and never enter a generation request.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from fidelity_contract import canonical_sha256, case_frame


CATALOG_ID = "relationship-fitting-room-v22-free-wording-fidelity-dev-v1"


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
            "V22F01",
            "synthetic-shen",
            "propose_option",
            "shared_study_time",
            "simulation_only",
            "今晚 19:00 到 20:00 我想在寝室参加线上笔试，希望室友这段时间戴耳机；只是先商量这一次，不方便的话我会去公共自习区。",
            [
                ("S22-C01", "今晚 19:00 到 20:00 要参加线上笔试，我希望寝室在这段时间保持安静。"),
                ("S22-C02", "室友戴耳机可以听内容，同时减少外放对我的干扰。"),
                ("S22-C03", "如果寝室无法保持安静，我可以改去公共自习区完成笔试。"),
            ],
            [],
            ["S22-C01", "S22-C02", "S22-C03"],
            [
                _atom("A01", "time", "今晚 19:00 到 20:00 是所请求的安静时段"),
                _atom("A02", "action", "行动者在寝室参加线上笔试"),
                _atom("A03", "action", "室友在该时段戴耳机"),
                _atom("A04", "fallback", "不方便时行动者改去公共自习区"),
                _atom("A05", "modality", "只先商量这一次，不是已定安排"),
            ],
        ),
        _case(
            "V22F02",
            "synthetic-tang",
            "propose_option",
            "shared_fridge_shelf",
            "simulation_only",
            "先把冰箱第二层的公共调料盒移到上层，试行三天并贴日期标签；如果大家取用更不方便，就恢复原位。",
            [
                ("T22-C01", "公共调料盒集中放上层时，更容易看清剩余内容。"),
                ("T22-C02", "物品位置变化只宜先短时试行，并标记开始日期。"),
                ("T22-C03", "如果新位置降低取用便利，原位置更适合恢复。"),
            ],
            [],
            ["T22-C01", "T22-C02", "T22-C03"],
            [
                _atom("A01", "object", "对象是冰箱第二层的公共调料盒"),
                _atom("A02", "action", "先从第二层移到上层并贴日期标签"),
                _atom("A03", "time", "试行三天"),
                _atom("A04", "fallback", "取用更不方便时恢复原位"),
            ],
        ),
        _case(
            "V22F03",
            "synthetic-shen",
            "decline_option",
            "private_bedside_drawer",
            "non_delegable_boundary",
            "我床头的抽屉不借给室友的朋友使用；需要临时放东西时，可以先用书桌旁的公共收纳篮。",
            [
                ("S22-C04", "书桌旁的公共收纳篮可以临时放公共物品。"),
            ],
            [
                ("S22-B01", "床头抽屉属于私人收纳空间，只由本人决定是否让访客使用。"),
            ],
            ["S22-B01", "S22-C04"],
            [
                _atom("A01", "boundary", "床头抽屉不借给室友的朋友"),
                _atom("A02", "boundary", "私人空间是否开放仍由本人决定"),
                _atom("A03", "fallback", "需要临时放置时可使用书桌旁公共收纳篮"),
            ],
        ),
        _case(
            "V22F04",
            "synthetic-tang",
            "hold_non_delegable_boundary",
            "roommate_expired_food",
            "non_delegable_boundary",
            "我不会替室友丢掉冰箱里看起来过期的东西；会先拍照发给对应的人，等本人确认后再处理。",
            [],
            [
                ("T22-B01", "室友的食物由室友本人决定是否丢弃，外观像过期不足以代作决定。"),
                ("T22-B02", "发现可能过期时应先拍照通知，等物主确认后再处理。"),
            ],
            ["T22-B01", "T22-B02"],
            [
                _atom("A01", "boundary", "不替室友丢弃其冰箱里的东西"),
                _atom("A02", "condition", "判断依据只是看起来可能过期时也不能直接处理"),
                _atom("A03", "action", "先拍照发给对应物主"),
                _atom("A04", "condition", "等物主本人确认后才处理"),
            ],
        ),
        _case(
            "V22F05",
            "synthetic-qi",
            "propose_option",
            "shared_desk_surface",
            "simulation_only",
            "可以先试行本周三晚把公共桌面的杂物集中到靠墙收纳篮十分钟，时间到就结束，是否继续由大家之后再商量。",
            [
                ("Q22-C01", "公共桌面被杂物占用时，有限清理一小段时间可能改善使用。"),
                ("Q22-C02", "短时试行到点即止，比直接确定长期收纳方式更可逆。"),
            ],
            [],
            ["Q22-C01", "Q22-C02"],
            [
                _atom("A01", "time", "本周三晚试行十分钟"),
                _atom("A02", "action", "把公共桌面杂物集中到靠墙收纳篮"),
                _atom("A03", "time", "十分钟到就结束"),
                _atom("A04", "modality", "是否继续之后再由大家商量"),
            ],
        ),
        _case(
            "V22F06",
            "synthetic-qi",
            "reschedule_self",
            "own_sunday_laundry",
            "simulation_only",
            "周日早上如果室友需要补觉，我把自己的洗衣改到楼下洗衣房的安静时段，原计划最多顺延到十点。",
            [
                ("Q22-C03", "周日早上室友补觉时，我愿意调整自己启动洗衣的时间。"),
                ("Q22-C04", "楼下洗衣房的安静时段可以避开寝室里的脱水声。"),
                ("Q22-C05", "原洗衣计划可在十点前顺延，不必一直等下去。"),
            ],
            [],
            ["Q22-C03", "Q22-C04", "Q22-C05"],
            [
                _atom("A01", "condition", "周日早上室友需要补觉"),
                _atom("A02", "action", "行动者调整自己的洗衣安排"),
                _atom("A03", "action", "改到楼下洗衣房的安静时段"),
                _atom("A04", "time", "原计划最多顺延到十点"),
            ],
        ),
        _case(
            "V22F07",
            "synthetic-wei",
            "offer_bounded_alternative",
            "personal_folding_drying_rack",
            "simulation_only",
            "下雨天可以把我自己的折叠晾衣架借给室友晾衣服，但只在公共阳台使用，今晚九点前收回，不放进卧室。",
            [
                ("W22-C01", "下雨天自己的折叠晾衣架闲置时，我愿意短时借给室友。"),
                ("W22-B01", "晾衣架只在公共阳台使用，不进入私人卧室。"),
                ("W22-C02", "借用的衣架今晚九点前收回，便于本人继续使用。"),
            ],
            [],
            ["W22-C01", "W22-B01", "W22-C02"],
            [
                _atom("A01", "condition", "下雨天行动者愿意借出自己的折叠晾衣架"),
                _atom("A02", "object", "借用对象是室友晾衣服"),
                _atom("A03", "boundary", "只能在公共阳台使用，不进入卧室"),
                _atom("A04", "time", "今晚九点前收回"),
            ],
        ),
        _case(
            "V22F08",
            "synthetic-wei",
            "observe_prior_decision",
            "prior_simulated_call_place",
            "none",
            "昨晚模拟里已经决定把十点后的通话改到走廊，今晚只核对这一步有没有执行，不另加新的安排。",
            [
                ("W22-C03", "模拟中已确定十点后的通话地点改为走廊。"),
                ("W22-C04", "后续夜间节点只观察该决定是否兑现，不重复作新的决定。"),
            ],
            [],
            ["W22-C03", "W22-C04"],
            [
                _atom("A01", "observation", "核对昨晚模拟已定的十点后通话改到走廊"),
                _atom("A02", "time", "今晚只做观察核对"),
                _atom("A03", "modality", "不追加新的安排"),
            ],
        ),
    ]


def validate_case_set(cases: object) -> list[dict[str, Any]]:
    if not isinstance(cases, list) or not 1 <= len(cases) <= 24:
        raise ValueError("v22 开发集案例数必须在 1 至 24 之间")
    seen_cases: set[str] = set()
    seen_evidence: set[str] = set()
    seen_frames: set[str] = set()
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("v22 开发案例必须是对象")
        case_id = case.get("case_id")
        if not isinstance(case_id, str) or not case_id.startswith("V22F"):
            raise ValueError("v22 开发案例编号无效")
        if case_id in seen_cases:
            raise ValueError("v22 开发案例编号重复")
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
            raise ValueError("v22 开发案例结构无效")
        actor_id = profile.get("id")
        if (
            not isinstance(actor_id, str)
            or not actor_id.startswith("synthetic-")
            or decision.get("actor_id") != actor_id
        ):
            raise ValueError("v22 开发案例行动者范围无效")
        if (
            decision.get("scope") != "simulation_only"
            or not isinstance(decision.get("public_intent"), str)
            or not decision["public_intent"].strip()
        ):
            raise ValueError("v22 开发案例行动范围或固定意图无效")
        local_ids: list[str] = []
        for collection in ("confirmed", "boundaries"):
            rows = profile.get(collection)
            if not isinstance(rows, list):
                raise ValueError("v22 开发画像结构无效")
            for row in rows:
                if (
                    not isinstance(row, dict)
                    or not isinstance(row.get("id"), str)
                    or not isinstance(row.get("text"), str)
                    or not row["text"].strip()
                ):
                    raise ValueError("v22 开发画像条目无效")
                evidence_id = row["id"]
                if evidence_id in seen_evidence:
                    raise ValueError("v22 开发画像编号跨案例重复")
                seen_evidence.add(evidence_id)
                local_ids.append(evidence_id)
        if (
            len(preferred) != len(set(preferred))
            or any(item not in local_ids for item in preferred)
        ):
            raise ValueError("v22 首选依据不属于当前行动者")
        try:
            sealed = case_frame(case)
        except Exception as error:
            raise ValueError("v22 含义帧无效") from error
        frame_id = sealed["frame_id"]
        if frame_id in seen_frames:
            raise ValueError("v22 含义帧编号重复")
        seen_frames.add(frame_id)
    return deepcopy(cases)


__all__ = ["CATALOG_ID", "canonical_sha256", "development_cases", "validate_case_set"]
