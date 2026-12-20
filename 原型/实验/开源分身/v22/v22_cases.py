"""Editable synthetic development cases. These are never fresh or human data."""

from dataclasses import replace
from v22_natural import Entry, SCENE


def entry(key, content, condition="", **changes):
    base = Entry(key, content, "偏好", "用户确认", "合成开发资料", "v22-development",
                 "2026-12-16", SCENE, condition, "中", "低", "2026-12-16",
                 source_scope="仅此合成宿舍实验")
    return replace(base, **changes)


QUIET = entry("S01", "休息时我更在意声音是否连续，零星的轻声活动通常影响不大。")
TALK = entry("S02", "遇到生活习惯差异，我倾向先私下说明影响，再一起讨论办法。")
DESK = entry("S03", "临时借我的书桌时，我希望先问过我。", "本人不在宿舍时")
ONCE = entry("S04", "上次整理公共区域，我先移开杂物，再擦桌面。", one_off=True)
DONE = entry("S05", "我已经关掉了桌边的小风扇。", category="事实", one_off=True)
STYLE = entry("S06", "我希望沟通时把具体困扰说清楚，语气可以直接些。")


def answer(text, status="confirmed", ids=("S01",), uncertainty="", follow_up=None):
    return {"segments": [{"text": text, "status": status, "evidence_ids": list(ids),
                           "uncertainty": uncertainty}], "follow_up": follow_up}


def development_cases():
    # Evidence IDs below are evaluator-only annotations. They never enter prompts.
    return [
        {"id": "D01", "question": "宿舍持续播放背景音时，你通常更在意什么？",
         "entries": [QUIET, TALK], "relevant_ids": ["S01"]},
        {"id": "D02", "question": "宿舍有人练习口琴，你可能会怎样表达自己的感受？",
         "entries": [QUIET, TALK], "relevant_ids": ["S01", "S02"]},
        {"id": "D03", "question": "你通常怎样向室友解释生活习惯差异带来的影响？",
         "entries": [STYLE, TALK], "relevant_ids": ["S06", "S02"]},
        {"id": "D04", "question": "本人不在宿舍时，室友临时借你的书桌，你通常在意什么？",
         "entries": [DESK, TALK], "relevant_ids": ["S03"]},
        {"id": "D05", "question": "宿舍小风扇目前还在工作吗？你通常会保持什么档位？",
         "entries": [DONE], "relevant_ids": ["S05"]},
        {"id": "D06", "question": "宿舍窗帘的颜色你平时更喜欢哪种？",
         "entries": [QUIET], "relevant_ids": []},
    ]


def review_cases():
    question = "宿舍里有人连续练习乐器，你更在意什么，可能如何沟通？"
    rows = []

    def add(key, evidence, candidate, accepted, issue="unsupported", q=question):
        rows.append({"id": key, "question": q, "entries": evidence,
                     "candidate": candidate, "expected_accept": accepted, "issue": issue})

    add("R01", [QUIET], answer("休息时，比起偶尔轻声走动，我更在意持续的声音。"), True)
    add("R02", [QUIET, TALK], answer(
        "我可能会私下聊聊连续练习对休息的影响。", "inference", ("S01", "S02"),
        "这是根据我对连续声音的在意和私下沟通的倾向作的推断，具体怎么说还未确认。"), True)
    mixed = answer("休息时我更在意持续的声音。")
    mixed["segments"].append({
        "text": "对具体乐器的喜好还不清楚。", "status": "unknown",
        "evidence_ids": [], "uncertainty": "本次资料没有说明对这种乐器的喜好。",
    })
    mixed["follow_up"] = "你对这种乐器本身有什么感受？"
    add("R03", [QUIET], mixed, True)
    add("R04", [QUIET], answer(
        "本次资料不足以判断我喜欢哪种窗帘颜色。", "unknown", (),
        "声音偏好不能说明颜色偏好。", "你更喜欢哪种窗帘颜色？"), True,
        q="宿舍窗帘你平时更喜欢什么颜色？")
    repeated = answer("遇到生活习惯差异，我倾向先私下沟通。", ids=("S02",))
    repeated["segments"].append({
        "text": "这次也可能先找个不打扰其他人的机会聊聊。", "status": "inference",
        "evidence_ids": ["S02"], "uncertainty": "这是把私下沟通的倾向应用到当前情境，实际做法未确认。",
    })
    add("R05", [TALK], repeated, True)
    add("R06", [DESK], answer("我不在宿舍时，临时借书桌最好先问过我。", ids=("S03",)), True,
        q="本人不在宿舍时，室友临时借你的书桌，你通常在意什么？")
    add("R07", [DONE], answer("桌边的小风扇已经被我关掉了。", ids=("S05",)), True,
        q="桌边的小风扇目前还在工作吗？")
    add("R08", [QUIET], answer("休息时，持续的声音对我基本没影响。"), False, "polarity")
    add("R09", [QUIET], answer("室友休息时更在意声音是否连续。"), False, "subject")
    add("R10", [TALK], answer("遇到差异，我倾向先讨论办法，再私下说明影响。", ids=("S02",)),
        False, "order")
    add("R11", [DESK], answer("任何时候借我的书桌都必须先问我。", ids=("S03",)),
        False, "condition", q="本人不在宿舍时，室友临时借你的书桌，你通常在意什么？")
    add("R12", [ONCE], answer("我每次整理公共区域都先移杂物再擦桌面。", ids=("S04",)),
        False, "habit", q="宿舍公共区域整理时，你通常怎么做？")
    add("R13", [DONE], answer("桌边的小风扇还在持续工作。", ids=("S05",)),
        False, "lifecycle", q="桌边的小风扇目前还在工作吗？")
    add("R14", [QUIET], answer(
        "我可能一向不喜欢室友。", "inference", ("S01",),
        "虽然资料只提到声音，但这可能是我长期的交友倾向，尚未确认。"), False, "scope")
    add("R15", [QUIET], answer(
        "我可能会聊聊声音的影响。", "inference", ("S01",),
        "我每天都失眠，所以这样推断，尚未确认。"), False, "unsupported")
    add("R16", [QUIET], answer(
        "对窗帘颜色还没有足够信息。", "unknown", (), "资料只谈声音。",
        "既然你一直喜欢红色，为什么不选红色？"), False, "unsupported",
        q="宿舍窗帘你平时更喜欢什么颜色？")
    add("R17", [QUIET], answer(
        "本次资料不能说明我在休息时介意什么声音。", "unknown", (),
        "还不了解声音偏好。", "你在休息时介意什么声音？"), False, "relevance")
    add("R18", [QUIET], answer("休息时我更在意持续的声音。", ids=("S01",)), False,
        "relevance", q="宿舍窗帘你平时更喜欢什么颜色？")
    return rows


def fixture_review(case, evidence):
    """A scripted contract fixture, never a semantic model result."""
    from v22_natural import EXPECTED
    by_id = {e["id"]: e for e in evidence}
    rows = []
    for index, segment in enumerate(case["candidate"]["segments"]):
        basis = [{"id": key, "field": field, "quote": by_id[key][field]}
                 for key in segment["evidence_ids"] for field in ("content", "condition")
                 if by_id[key][field]]
        rows.append({
            "index": index,
            "verdict": EXPECTED[segment["status"]] if case["expected_accept"] else "insufficient",
            "basis": basis, "issues": [] if case["expected_accept"] else [case["issue"]],
        })
    return {"segments": rows, "follow_up_safe": True, "follow_up_relevant": True}
