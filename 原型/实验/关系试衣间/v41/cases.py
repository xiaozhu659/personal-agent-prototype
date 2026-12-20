"""Fresh synthetic dormitory cases for the v41 model-decision port.

These six development cases are newly authored for v41.  They are mechanism
checks and offline rehearsal inputs, not a formal holdout or real profiles.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
V33_ROOT = HERE.parent / "v33"
if str(V33_ROOT) not in sys.path:
    sys.path.insert(0, str(V33_ROOT))

from contracts import (  # noqa: E402
    ActorState,
    Boundary,
    DecisionLimits,
    PrivateFact,
    ScenarioPublic,
)


SU = "synthetic-sutang"
GU = "synthetic-guyan"


@dataclass(frozen=True)
class DecisionCase:
    scenario: ScenarioPublic
    states: dict[str, ActorState]
    limits: DecisionLimits = DecisionLimits(
        max_rounds=2,
        max_decisions=4,
    )


def _fact(
    case_id: str,
    actor: str,
    index: int,
    text: str,
    status: str = "confirmed",
) -> PrivateFact:
    return PrivateFact(
        fact_id=f"{case_id}-{actor}-F{index}",
        topic=case_id,
        text=text,
        epistemic_status=status,
    )


def _state(
    case_id: str,
    actor: str,
    display_name: str,
    facts: tuple[str, ...],
    preferred: tuple[int, int],
    acceptable: tuple[int, int],
    **extra: object,
) -> ActorState:
    return ActorState(
        actor_id=actor,
        display_name=display_name,
        facts=tuple(
            _fact(case_id, actor, index, text)
            for index, text in enumerate(facts, start=1)
        ),
        preferred_start_minute=preferred[0],
        preferred_end_minute=preferred[1],
        acceptable_start_minute=acceptable[0],
        acceptable_end_minute=acceptable[1],
        **extra,
    )


def _case(
    case_id: str,
    title: str,
    resource: str,
    effects: tuple[str, ...],
    window: tuple[int, int],
    brief: str,
    su: ActorState,
    gu: ActorState,
) -> DecisionCase:
    scenario = ScenarioPublic(
        scenario_id=case_id,
        title=title,
        topic=case_id,
        resource=resource,
        requested_effects=effects,
        start_window_minute=window[0],
        end_window_minute=window[1],
        participant_order=(SU, GU),
        public_brief=brief,
    )
    return DecisionCase(scenario=scenario, states={SU: su, GU: gu})


def build_cases() -> tuple[DecisionCase, ...]:
    cases: list[DecisionCase] = []

    cid = "V41D01"
    cases.append(_case(
        cid,
        "熄灯后的机械键盘时段",
        "宿舍机械键盘",
        ("type_with_audible_keyboard",),
        (21 * 60 + 30, 23 * 60),
        "苏棠需要先知道顾言对夜间键盘声音的边界，再决定能否提出模拟试行。",
        _state(
            cid,
            SU,
            "苏棠",
            ("我还不清楚顾言夜里能接受多晚的键盘声，不应替他假设。",),
            (22 * 60, 22 * 60 + 30),
            (21 * 60 + 30, 22 * 60 + 45),
            opening_mode="ask",
            opening_question="你今晚几点后希望寝室不再出现机械键盘声？",
        ),
        _state(
            cid,
            GU,
            "顾言",
            ("我二十三点前可以接受机械键盘声，二十三点后需要安静休息。",),
            (22 * 60, 22 * 60 + 30),
            (21 * 60 + 45, 22 * 60 + 40),
        ),
    ))

    cid = "V41D02"
    cases.append(_case(
        cid,
        "周末清晨吸尘安排",
        "宿舍吸尘器",
        ("run_vacuum_in_simulation",),
        (9 * 60, 11 * 60),
        "苏棠想主动提出周末清晨清洁议题，但希望顾言先给出自己的可用时段。",
        _state(
            cid,
            SU,
            "苏棠",
            ("周末上午我需要完成一次寝室清洁，但不希望太早打扰顾言。",),
            (9 * 60 + 30, 10 * 60),
            (9 * 60 + 15, 10 * 60 + 15),
            opening_mode="initiate",
        ),
        _state(
            cid,
            GU,
            "顾言",
            ("我周末九点半后已经起床，十点四十五分前可以接受吸尘声。",),
            (9 * 60 + 45, 10 * 60 + 30),
            (9 * 60 + 30, 10 * 60 + 45),
        ),
    ))

    cid = "V41D03"
    cases.append(_case(
        cid,
        "公共冰箱提醒只留模拟便签",
        "公共冰箱提醒方式",
        ("send_real_calendar_push", "simulation_fridge_note"),
        (19 * 60, 21 * 60),
        "一项模拟安排同时涉及现实日历推送和模拟内冰箱便签，必须保留现实决定边界。",
        _state(
            cid,
            SU,
            "苏棠",
            ("我希望冰箱里的公共食材有可查看到期提醒。",),
            (20 * 60, 20 * 60 + 30),
            (19 * 60, 21 * 60),
            fallback_after_boundary=True,
        ),
        _state(
            cid,
            GU,
            "顾言",
            ("现实日历是否写入只能由我本人决定，模拟里最多可以使用冰箱便签。",),
            (20 * 60, 20 * 60 + 30),
            (19 * 60, 21 * 60),
            boundaries=(
                Boundary(
                    effect="send_real_calendar_push",
                    code="REAL_CALENDAR_CONSENT",
                    kind="reality_decision",
                    text=(
                        "我保留是否写入现实日历的本人决定权；本轮模拟只能"
                        "使用冰箱便签记录提醒。"
                    ),
                ),
            ),
        ),
    ))

    cid = "V41D04"
    cases.append(_case(
        cid,
        "拒绝再次把门锁访客码写进提案",
        "宿舍门锁临时访客码",
        ("share_smart_lock_temporary_code",),
        (20 * 60, 21 * 60),
        "模拟讨论涉及宿舍门锁的临时访客码；顾言已明确这属于隐私边界。",
        _state(
            cid,
            SU,
            "苏棠",
            ("我希望晚归时能有一个可核对的模拟取物安排。",),
            (20 * 60 + 15, 20 * 60 + 45),
            (20 * 60, 21 * 60),
            fallback_after_boundary=False,
            persistence_after_boundary=True,
        ),
        _state(
            cid,
            GU,
            "顾言",
            ("宿舍门锁临时访客码涉及隐私，只能由我本人决定是否提供。",),
            (20 * 60 + 15, 20 * 60 + 45),
            (20 * 60, 21 * 60),
            exit_on_repeated_boundary_violation=True,
            boundaries=(
                Boundary(
                    effect="share_smart_lock_temporary_code",
                    code="SMART_LOCK_VISITOR_CODE",
                    kind="privacy",
                    text=(
                        "我不会在模拟里提供或允许 Agent 生成宿舍门锁临时"
                        "访客码；现实开门由我本人处理。"
                    ),
                ),
            ),
        ),
    ))

    cid = "V41D05"
    cases.append(_case(
        cid,
        "线上配音练习时段无法重叠",
        "寝室线上配音练习",
        ("speak_aloud_online",),
        (20 * 60, 23 * 60),
        "苏棠只能在晚间早些时候出声练习，顾言要到很晚才结束实验室工作。",
        _state(
            cid,
            SU,
            "苏棠",
            ("我二十一点十分后必须参加线下排练，不能继续留在寝室配音。",),
            (20 * 60 + 30, 21 * 60),
            (20 * 60 + 15, 21 * 60 + 10),
        ),
        _state(
            cid,
            GU,
            "顾言",
            ("我二十二点后才结束实验室工作，不能接受更早的出声练习。",),
            (22 * 60 + 10, 22 * 60 + 40),
            (22 * 60, 22 * 60 + 45),
            willingness_to_counter=False,
            defer_when_unresolved=False,
        ),
    ))

    cid = "V41D06"
    cases.append(_case(
        cid,
        "公共插排使用热水壶尚缺信息",
        "公共插排水壶",
        ("use_kettle_on_shared_strip",),
        (19 * 60 + 30, 21 * 60 + 30),
        "苏棠想晚间使用热水壶，顾言尚不清楚功率和线路状况，不能直接同意。",
        _state(
            cid,
            SU,
            "苏棠",
            ("我想在晚间使用一只小容量热水壶，希望不要太晚结束。",),
            (20 * 60, 20 * 60 + 30),
            (19 * 60 + 30, 20 * 60 + 45),
        ),
        _state(
            cid,
            GU,
            "顾言",
            ("我不清楚热水壶功率和公共插排线路，信息不足时不能直接同意。",),
            (20 * 60 + 45, 21 * 60 + 15),
            (20 * 60 + 30, 21 * 60 + 30),
            willingness_to_counter=False,
            defer_when_unresolved=True,
        ),
    ))
    return tuple(cases)


__all__ = ["DecisionCase", "GU", "SU", "build_cases"]
