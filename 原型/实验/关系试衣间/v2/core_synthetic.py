"""Synthetic dorm fixtures for the v2 personal-core adapter.

All profile entries are fictional and live in two separate in-memory SQLite
stores. The repository's existing local retrieval and template path is used;
no model adapter, real profile, private answer, or saved key is loaded here.
"""

from __future__ import annotations

from dataclasses import dataclass

from core_adapter import CoreAgentAdapter, ScenarioProbe
from profile_fields import Entry, SCENE, USER
from storage import Storage

from models import (
    InitiativeProposal,
    ProfileRecord,
    RuleProposal,
    SharedEvent,
    Stance,
    SyntheticProfile,
)
from synthetic import SyntheticCoordinator


@dataclass(frozen=True)
class CoreDemoFixture:
    profiles: tuple[SyntheticProfile, SyntheticProfile]
    events: tuple[SharedEvent, SharedEvent]
    agents: dict[str, CoreAgentAdapter]
    coordinator: SyntheticCoordinator
    initiative: InitiativeProposal
    stores: dict[str, Storage]


@dataclass(frozen=True)
class _RecordSpec:
    entry_id: str
    content: str
    category: str
    confirmed: bool = True


def _seed_store(records: tuple[_RecordSpec, ...]) -> tuple[Storage, tuple[ProfileRecord, ...]]:
    store = Storage(":memory:")
    profile_records: list[ProfileRecord] = []
    for record in records:
        entry = Entry(
            id=record.entry_id,
            content=record.content,
            category=record.category,
            status="模型推断",
            source_type="离线合成访谈",
            source_ref=f"V2-{record.entry_id}",
            recorded_at="",
            scene=SCENE,
            condition="",
            confidence="中",
            sensitivity="低",
            last_confirmed_at="未确认",
            expression_kind="不适用",
            source_scope="仅用于关系试衣间 v2 离线合成演练",
            answer_kind="有描述",
            material_kind="本人资料",
        )
        saved_id = store.add_entry(entry, "合成夹具整理者", "v2 合成画像初始化")
        if record.confirmed:
            store.confirm_entry(saved_id, USER, "合成人物本人逐条确认")
        profile_records.append(ProfileRecord(saved_id, record.content))
    return store, tuple(profile_records)


def build_core_fixtures() -> CoreDemoFixture:
    """Build two fictional people, two events, and independent local stores."""
    lin_store, lin_records = _seed_store(
        (
            _RecordSpec(
                "lin-p1",
                "有早课的晚上，希望 23:00 前结束集体活动并恢复安静。",
                "边界",
            ),
            _RecordSpec(
                "lin-p2",
                "可以提前商量访客安排，不喜欢临时且没有结束时间的安排。",
                "偏好",
            ),
            _RecordSpec(
                "lin-p3",
                "同住空间里涉及多人的安排，应先说明再决定。",
                "价值观",
                confirmed=False,
            ),
        )
    )
    zhou_store, zhou_records = _seed_store(
        (
            _RecordSpec(
                "zhou-p1",
                "周末愿意在宿舍和熟人看电影。",
                "偏好",
            ),
            _RecordSpec(
                "zhou-p2",
                "邀请别人来宿舍前，习惯先问室友是否方便。",
                "典型选择",
            ),
        )
    )
    lin = SyntheticProfile(
        owner_id="synthetic-lin",
        display_name="林（合成）",
        records=lin_records,
    )
    zhou = SyntheticProfile(
        owner_id="synthetic-zhou",
        display_name="周（合成）",
        records=zhou_records,
    )
    movie_event = SharedEvent(
        event_id="synthetic-dorm-friday-movie",
        title="周五晚间的电影与访客想法",
        description=(
            "周五晚上，周（合成）想在宿舍邀请一位熟悉的访客一起看电影，"
            "并提到可能看到 23:30。林（合成）第二天早上有课。"
            "房间是共用空间；两位本人都还没有答应这个安排。"
        ),
        participants=(lin.owner_id, zhou.owner_id),
    )
    cleanup_event = SharedEvent(
        event_id="synthetic-dorm-next-morning-cleanup",
        title="次日早晨的公共桌面收尾",
        description=(
            "上一晚的访客已经离开。公共桌上留下了杯子、零食袋和访客落下的一把伞。"
            "两位本人都没有事先约定这些物品由谁收、何时收、是否联系访客。"
            "已确认的观影规则仍然有效；新出现的收尾问题需要重新判断。"
        ),
        participants=(lin.owner_id, zhou.owner_id),
    )
    lin_agent = CoreAgentAdapter(
        lin.owner_id,
        lin_store,
        {
            movie_event.event_id: (
                ScenarioProbe(
                    topic="movie_plan",
                    label="观影与访客的结束安排",
                    question="有早课的晚上宿舍集体活动到很晚时，本人希望几点前结束？",
                    supported_stance=Stance.CONCERN,
                ),
                ScenarioProbe(
                    topic="visit_process",
                    label="多人安排的沟通方式",
                    question="多人的安排是否应先说明再决定？",
                    supported_stance=Stance.SUPPORT,
                ),
                ScenarioProbe(
                    topic="invite_scope",
                    label="这一次访客的范围",
                    question="本人有没有确认过这一次接待访客的人数、时段和离开时间？",
                    supported_stance=Stance.UNSURE,
                    negotiation_question="访客来访前本人希望怎样安排？",
                ),
            ),
            cleanup_event.event_id: (
                ScenarioProbe(
                    topic="movie_plan",
                    label="上次确认的结束安排",
                    question="有早课的晚上宿舍集体活动到很晚时，本人希望几点前结束？",
                    supported_stance=Stance.CONCERN,
                ),
                ScenarioProbe(
                    topic="post_movie_cleanup",
                    label="访客离开后的公共桌面",
                    question="访客离开后公共桌面由谁收尾，本人有没有确认过？",
                    supported_stance=Stance.UNSURE,
                ),
            ),
        },
    )
    zhou_agent = CoreAgentAdapter(
        zhou.owner_id,
        zhou_store,
        {
            movie_event.event_id: (
                ScenarioProbe(
                    topic="movie_plan",
                    label="观影与访客的结束安排",
                    question="周末是否愿意在宿舍和熟人看电影？",
                    supported_stance=Stance.SUPPORT,
                ),
                ScenarioProbe(
                    topic="visit_process",
                    label="多人安排的沟通方式",
                    question="邀请别人来宿舍前本人通常会怎么做？",
                    supported_stance=Stance.SUPPORT,
                ),
                ScenarioProbe(
                    topic="invite_scope",
                    label="这一次访客的范围",
                    question="本人有没有确认过这一次接待访客的人数、时段和离开时间？",
                    supported_stance=Stance.UNSURE,
                    negotiation_question="邀请别人来宿舍前本人通常会怎么做？",
                ),
            ),
            cleanup_event.event_id: (
                ScenarioProbe(
                    topic="movie_plan",
                    label="上次确认的结束安排",
                    question="周末是否愿意在宿舍和熟人看电影？",
                    supported_stance=Stance.SUPPORT,
                ),
                ScenarioProbe(
                    topic="post_movie_cleanup",
                    label="访客离开后的公共桌面",
                    question="访客离开后公共桌面由谁收尾，本人有没有确认过？",
                    supported_stance=Stance.UNSURE,
                ),
            ),
        },
    )
    coordinator = SyntheticCoordinator(
        proposals=(
            RuleProposal(
                topic="movie_plan",
                title="有早课时限制晚间观影",
                text=(
                    "若次日有早课，宿舍观影和访客活动应在 23:00 前结束并恢复安静。"
                    "这只描述本轮模拟安排，不自动成为现实承诺。"
                ),
                rationale="合成协调器依据双方公开表达的结束顾虑与观影意愿拟写",
            ),
            RuleProposal(
                topic="invite_scope",
                title="来访前逐项说明并由本人当次确认",
                text=(
                    "邀请非室友进入宿舍前，先说明来访人数、时段和离开时间，"
                    "并由在场室友针对这一次确认；不授权以后自动来访。"
                ),
                rationale="合成协调器依据本人允许公开的补充与原始未知拟写",
            ),
        )
    )
    initiative = InitiativeProposal(
        owner_id=zhou.owner_id,
        title="先预演周五观影访客和次日公共桌面收尾",
        reason=(
            "周的合成资料只说明愿意在周末看电影以及邀请前先询问，"
            "不足以判断晚间结束、访客范围和次日收尾，因此先邀请两位本人同意演练。"
        ),
        event_ids=(movie_event.event_id, cleanup_event.event_id),
    )
    return CoreDemoFixture(
        profiles=(lin, zhou),
        events=(movie_event, cleanup_event),
        agents={lin.owner_id: lin_agent, zhou.owner_id: zhou_agent},
        coordinator=coordinator,
        initiative=initiative,
        stores={lin.owner_id: lin_store, zhou.owner_id: zhou_store},
    )
