"""Local Gradio chat companion for the single-person dorm-agent prototype."""

from __future__ import annotations

import argparse
from dataclasses import replace
from functools import wraps
import os
import threading
import uuid

from core import ASKERS, Answer, answer_question
from local_reranker import try_load_local_retrieval_provider
from model_gate import AdapterCallError
from profile_feedback import FeedbackSession
from profile_fields import CATEGORIES, SCENE, USER
from storage import Storage


def _serialized(method):
    @wraps(method)
    def call(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    return call


class _NoExternalAdapter:
    """Keep this UI offline even if another UI enabled a permission in the DB."""

    def call(self, point: int, payload: dict) -> object:
        raise AdapterCallError("聊天附加入口当前关闭外部模型调用")


def default_database_path() -> str:
    from app import default_database_path as desktop_default_database_path

    return desktop_default_database_path()


class LocalChatService:
    """Routes one browser conversation through the existing core and profile."""

    def __init__(self, store: Storage, retrieval_provider, retrieval_note: str):
        self.store = store
        self.retrieval_provider = retrieval_provider
        self.retrieval_note = retrieval_note
        self._conversations: dict[str, FeedbackSession | None] = {}
        self._temporary_evidence: dict[str, dict[str, str]] = {}
        self._lock = threading.RLock()

    def new_conversation(self) -> str:
        conversation_id = uuid.uuid4().hex
        with self._lock:
            self._conversations[conversation_id] = None
            self._temporary_evidence[conversation_id] = {}
        return conversation_id

    def end_conversation(self, conversation_id: str) -> None:
        with self._lock:
            self._conversations.pop(conversation_id, None)
            self._temporary_evidence.pop(conversation_id, None)

    def close(self) -> None:
        with self._lock:
            self._conversations.clear()
            self._temporary_evidence.clear()

    def ask(self, conversation_id: str, question: str, asker: str = ASKERS[0]) -> tuple[Answer, str]:
        question = question.strip()
        if not question:
            raise ValueError("请先输入一个宿舍场景问题")
        if asker not in ASKERS:
            raise ValueError("发问者角色无效")
        if self.retrieval_provider is None:
            raise ValueError(
                f"{self.retrieval_note}。本次未执行问答，也未改用关键词检索。"
            )
        with self._lock:
            if conversation_id not in self._conversations:
                raise ValueError("当前聊天已结束，请新建一段聊天")
            # A failed new question must not leave the previous event active.
            self._conversations[conversation_id] = None
            self._temporary_evidence[conversation_id] = {}
            answer = answer_question(
                self.store, question, asker, adapter=_NoExternalAdapter(),
                embedding_provider=self.retrieval_provider,
            )
            self._conversations[conversation_id] = FeedbackSession.from_answer(
                self.store, question, answer,
            )
        return answer, self._answer_details(answer)

    def reply_to_follow_up(
        self, conversation_id: str, reply: str,
    ) -> tuple[Answer, str, str]:
        reply = reply.strip()
        with self._lock:
            session = self._session(conversation_id)
            if not session.turn.follow_up:
                raise ValueError("当前回答没有待回复的追问")
            session.record_reply(reply, actor=USER)
            answer = session.continue_current(embedding_provider=self.retrieval_provider)
            # Keep the reply verbatim and attach the event question as its scope.
            # It remains a pending proposal until the profile owner approves it.
            proposal_id = session.propose_for_review(actor=USER)
            self._temporary_evidence[conversation_id] = {
                "SESSION-" + session.turn.id: reply,
            }
        return answer, self._answer_details(answer), proposal_id

    def _session(self, conversation_id: str) -> FeedbackSession:
        if conversation_id not in self._conversations:
            raise ValueError("当前聊天已结束，请新建一段聊天")
        session = self._conversations[conversation_id]
        if session is None:
            raise ValueError("请先提出一个问题")
        return session

    @_serialized
    def evidence_markdown(self, answer: Answer | None, conversation_id: str = "") -> str:
        if answer is None:
            return "尚无回答。"
        if not answer.evidence:
            evidence = "本次没有使用画像条目作为依据。"
        else:
            blocks = []
            for item in answer.evidence:
                entry = self.store.get_entry(item.id)
                if entry is None:
                    temporary = self._temporary_evidence.get(conversation_id, {}).get(item.id)
                    blocks.append(
                        f"**本人本次补充 · 仅当前事件**\n\n{temporary}\n\n尚未写入长期画像。"
                        if temporary else f"**{item.id}** 当前不可读取，请重新提问。"
                    )
                    continue
                blocks.append(
                    f"**{entry.id} · {entry.status} · 置信度 {entry.confidence}**\n\n"
                    f"{entry.content}\n\n适用范围：{entry.scope}\n\n"
                    f"来源：{entry.source_type} · {entry.source_ref}\n\n"
                    f"证据范围：{entry.source_scope}"
                )
            evidence = "\n\n---\n\n".join(blocks)
        return f"### 本次参考依据\n\n{evidence}"

    @staticmethod
    def _answer_details(answer: Answer) -> str:
        if answer.used_model:
            generation = "回答来自通过结构校验的模型候选，语义正确性仍需人工判断。"
        else:
            generation = "当前生产入口使用本机模板答复，尚未形成自然多轮模型聊天。"
        uncertainty = (
            "回答包含未知或未确认内容。"
            if any(term in answer.reply for term in ("未知", "尚未确认", "不确定"))
            else "本机答复未单独标记未知项。"
        )
        inference = (
            "答复中包含标明为推测的内容，请按未确认信息理解。"
            if "模型推断" in answer.reply
            else "本次答复没有单独的模型推断段落。"
        )
        follow_up = answer.follow_up or "当前回答没有追加追问。"
        note = answer.validation_note or generation
        return (
            f"### 回答状态\n\n{generation} 新问题会重新查询画像，当前不会把整段聊天历史输入生成核心。\n\n"
            f"### 推测与未知\n\n{inference} {uncertainty}\n\n"
            f"### 追问\n\n{follow_up}\n\n"
            f"### 运行说明\n\n{note}"
        )

    @_serialized
    def profile_markdown(self) -> str:
        entries = self.store.list_entries()
        if not entries:
            return "当前画像库没有条目。"
        return "\n\n".join(
            f"**{entry.id} · {entry.status} · {entry.category}**\n\n"
            f"{entry.content}\n\n适用范围：{entry.scope}"
            for entry in entries
        )

    @_serialized
    def target_choices(self) -> list[tuple[str, str]]:
        return [
            ("新增画像条目", ""),
            *[(f"{entry.id} · {entry.content[:40]}", entry.id)
              for entry in self.store.list_entries()],
        ]

    @_serialized
    def proposal_choices(self) -> list[tuple[str, str]]:
        return [
            (f"{item.id} · {item.review_status} · {item.content[:48]}", item.id)
            for item in self.store.list_proposals()
        ]

    @_serialized
    def proposal_snapshot(self, proposal_id: str):
        proposal = self.store.get_proposal(proposal_id) if proposal_id else None
        if proposal is None:
            return ("", "偏好", SCENE, "", "", "中", "本人原话", "有描述",
                    False, "无追问来源。", "请选择一条候选。")
        source = self.store.feedback_source(proposal_id)
        source_text = (
            f"原问题：{source.get('question', '')}\n\n"
            f"原回答：{source.get('answer', '')}\n\n"
            f"原追问：{source.get('follow_up', '')}\n\n"
            f"依据编号：{'、'.join(source.get('evidence_ids', []))}\n\n"
            f"本人回复原话：{source.get('reply', '')}"
            if source else "该候选没有追问反馈来源。"
        )
        status = f"{proposal.id} 当前为「{proposal.review_status}」。"
        return (
            proposal.content, proposal.category, proposal.scene, proposal.condition,
            proposal.valid_until, proposal.sensitivity, proposal.expression_kind,
            proposal.answer_kind, proposal.one_off, source_text, status,
        )

    @_serialized
    def edit_proposal(self, proposal_id: str, content: str, category: str, scene: str,
                      condition: str, valid_until: str, sensitivity: str,
                      expression_kind: str, answer_kind: str, one_off: bool,
                      reason: str) -> str:
        proposal = self.store.get_proposal(proposal_id) if proposal_id else None
        if proposal is None:
            raise ValueError("请先选择一条候选")
        updated = replace(
            proposal, content=content.strip(), category=category, scene=scene.strip(),
            condition=condition.strip(), valid_until=valid_until.strip(),
            sensitivity=sensitivity, expression_kind=expression_kind,
            answer_kind=answer_kind, one_off=one_off,
        )
        self.store.edit_proposal(updated, USER, reason.strip())
        return "候选已保存。请再次核对保存后的内容，再逐条批准。"

    @_serialized
    def review_proposal(self, proposal_id: str, decision: str, reason: str = "") -> str:
        if not proposal_id:
            raise ValueError("请先选择一条候选")
        default_reasons = {
            "approve": "本人批准系统自动整理的追问候选",
            "reject": "本人驳回系统自动整理的追问候选",
            "undo": "本人撤销先前批准的追问候选",
        }
        if decision not in default_reasons:
            raise ValueError("未知审核操作")
        reason = reason.strip() or default_reasons[decision]
        if decision == "approve":
            entry_id = self.store.approve_proposal(proposal_id, USER, reason)
            return f"已逐条批准并更新同一画像。新条目编号为 {entry_id}。"
        if decision == "reject":
            self.store.reject_proposal(proposal_id, USER, reason)
            return "候选已驳回，画像未改变。"
        if decision == "undo":
            self.store.undo_feedback_approval(proposal_id, USER, reason)
            return "已撤销本次批准。后续已有修改时系统会阻止覆盖。"
        raise ValueError("未知审核操作")


def build_app(service: LocalChatService):
    os.environ["GRADIO_ANALYTICS_ENABLED"] = "False"
    import gradio as gr

    with gr.Blocks(title="宿舍 Agent 聊天体验", analytics_enabled=False) as demo:
        conversation = gr.State("", time_to_live=3600, delete_callback=service.end_conversation)
        last_answer = gr.State(None)
        gr.Markdown(
            "# 宿舍 Agent 聊天体验\n"
            "> 本机单人原型，仅监听本机地址。聊天是“关系试衣间”的附加体验。"
            "当前调用既有个人 Agent 核心与模板答复，不代表多 Agent 场景模拟已经实现。"
            "此入口由画像本人在本机操作，发问者选项只改变模拟角色。"
        )
        with gr.Row():
            with gr.Column(scale=3):
                chat = gr.Chatbot(
                    label="宿舍场景交流", type="messages", height=480, allow_tags=False,
                )
                with gr.Row():
                    asker = gr.Dropdown(choices=list(ASKERS), value=ASKERS[0],
                                        label="发问者")
                    question = gr.Textbox(
                        label="提出一个宿舍分配场景问题",
                        placeholder="例如，室友临时想在晚上开视频，我会怎么回应？",
                        lines=2,
                    )
                with gr.Row():
                    send = gr.Button("发送", variant="primary")
                    clear = gr.Button("新建聊天")
                status = gr.Markdown()
                with gr.Accordion("查看回答、推测、未知与追问状态", open=True):
                    details = gr.Markdown("回答后显示。")
                with gr.Accordion("查看本次实际使用的依据", open=False):
                    evidence = gr.Markdown("回答后显示。")
                follow_up_reply = gr.Textbox(
                    label="回复 Agent 的追问",
                    placeholder="回复会用于当前事件，并自动整理成待审核候选。",
                    lines=2,
                    visible=False,
                )
                continue_button = gr.Button("发送回复并继续", visible=False)
                feedback_status = gr.Markdown(
                    "回复追问后会自动建立待审核候选，批准后才进入画像。"
                )
            with gr.Column(scale=2):
                with gr.Accordion("当前同一画像", open=False):
                    profile = gr.Markdown(service.profile_markdown())
                    refresh_profile = gr.Button("刷新画像")
                with gr.Accordion("候选审核与撤销", open=True):
                    proposals = gr.Dropdown(
                        choices=service.proposal_choices(), label="待核对与历史候选",
                    )
                    candidate_content = gr.Textbox(label="候选原文", lines=3, interactive=False)
                    candidate_category = gr.Dropdown(
                        choices=list(CATEGORIES), value="典型选择", label="类型",
                        interactive=False,
                    )
                    candidate_scene = gr.Textbox(label="场景", value=SCENE, interactive=False)
                    candidate_condition = gr.Textbox(
                        label="自动整理的适用范围", lines=3, interactive=False,
                    )
                    candidate_until = gr.Textbox(label="截止日期", interactive=False)
                    candidate_sensitivity = gr.Dropdown(
                        choices=["低", "中", "高"], value="中", label="敏感级别",
                        interactive=False,
                    )
                    candidate_expression = gr.Dropdown(
                        choices=["不适用", "本人原话", "临时拟写", "整理者概括"],
                        value="本人原话", label="表达来源",
                        interactive=False,
                    )
                    candidate_answer_kind = gr.Dropdown(
                        choices=["有描述", "没有", "不确定", "视情况而定", "跳过", "不适用"],
                        value="有描述", label="作答情况",
                        interactive=False,
                    )
                    candidate_one_off = gr.Checkbox(label="仅记录一次经历", interactive=False)
                    candidate_status = gr.Markdown("请选择一条候选。")
                    source = gr.Textbox(label="反馈来源", lines=8, interactive=False)
                    gr.Markdown("核对原话和自动附加的宿舍情境范围。批准后才写入画像并用于后续问答。")
                    with gr.Row():
                        approve = gr.Button("逐条批准", variant="primary")
                    with gr.Row():
                        reject = gr.Button("驳回候选")
                        undo = gr.Button("撤销已批准的反馈")
                    review_status = gr.Markdown("候选不会自动进入画像。")

        def submit(text, history, conversation_id, asker_value):
            history = list(history or [])
            conversation_id = conversation_id or service.new_conversation()
            try:
                answer, detail = service.ask(conversation_id, text or "", asker_value)
            except Exception as error:
                return (
                    history, conversation_id, None, "", str(error),
                    "尚未生成回答。", "尚无回答。", gr.update(value="", visible=False),
                    gr.update(visible=False),
                )
            history.extend([
                {"role": "user", "content": text.strip()},
                {"role": "assistant", "content": answer.reply},
            ])
            return (
                history, conversation_id, answer, "", "回答完成。",
                detail, service.evidence_markdown(answer, conversation_id),
                gr.update(value="", visible=bool(answer.follow_up)),
                gr.update(visible=bool(answer.follow_up)),
            )

        def continue_answer(text, history, conversation_id):
            history = list(history or [])
            try:
                answer, detail, proposal_id = service.reply_to_follow_up(
                    conversation_id, text or "",
                )
            except Exception as error:
                return (
                    history, gr.skip(), str(error), *[gr.skip() for _ in range(18)],
                )
            history.extend([
                {"role": "user", "content": f"回复追问：{text.strip()}"},
                {"role": "assistant", "content": answer.reply},
            ])
            snapshot = service.proposal_snapshot(proposal_id)
            return (
                history, answer,
                "回复已用于当前事件。系统已自动整理一条待审核候选。"
                "核对右侧原话和适用范围后，批准才会写入画像。",
                detail, gr.update(value="", visible=bool(answer.follow_up)),
                gr.update(visible=bool(answer.follow_up)),
                service.evidence_markdown(answer, conversation_id),
                "已自动整理为待审核候选，批准前不会进入画像。",
                gr.update(choices=service.proposal_choices(), value=proposal_id),
                *snapshot,
                "新候选等待本人批准或驳回，尚未写入画像。",
            )

        def new_chat(conversation_id):
            if conversation_id:
                service.end_conversation(conversation_id)
            return (
                [], service.new_conversation(), None, "", "已开始新聊天。",
                "回答后显示。", "尚无回答。", gr.update(visible=False),
                gr.update(value="", visible=False),
            )

        send.click(
            submit,
            inputs=[question, chat, conversation, asker],
            outputs=[
                chat, conversation, last_answer, question, status, details,
                evidence, follow_up_reply, continue_button,
            ],
        )
        question.submit(
            submit,
            inputs=[question, chat, conversation, asker],
            outputs=[
                chat, conversation, last_answer, question, status, details,
                evidence, follow_up_reply, continue_button,
            ],
        )
        continue_button.click(
            continue_answer,
            inputs=[follow_up_reply, chat, conversation],
            outputs=[chat, last_answer, status, details, follow_up_reply,
                     continue_button, evidence, feedback_status, proposals,
                     candidate_content, candidate_category, candidate_scene,
                     candidate_condition, candidate_until, candidate_sensitivity,
                     candidate_expression, candidate_answer_kind, candidate_one_off,
                     source, candidate_status, review_status],
        )
        clear.click(
            new_chat,
            inputs=[conversation],
            outputs=[
                chat, conversation, last_answer, question, status, details,
                evidence, continue_button, follow_up_reply,
            ],
        )

        def refresh_profile_view():
            return service.profile_markdown()

        refresh_profile.click(
            refresh_profile_view, outputs=[profile],
        )

        proposal_fields = [
            candidate_content, candidate_category, candidate_scene, candidate_condition,
            candidate_until, candidate_sensitivity, candidate_expression,
            candidate_answer_kind, candidate_one_off, source, candidate_status,
        ]
        proposals.change(
            service.proposal_snapshot, inputs=[proposals], outputs=proposal_fields,
        )

        def apply_review(proposal_id, decision):
            try:
                message = service.review_proposal(proposal_id, decision)
            except Exception as error:
                message = str(error)
            snapshot = service.proposal_snapshot(proposal_id)
            return (
                message, gr.update(choices=service.proposal_choices(), value=proposal_id),
                service.profile_markdown(), *snapshot,
            )

        review_outputs = [
            review_status, proposals, profile, candidate_content, candidate_category,
            candidate_scene, candidate_condition, candidate_until,
            candidate_sensitivity, candidate_expression, candidate_answer_kind,
            candidate_one_off, source, candidate_status,
        ]
        approve.click(
            lambda proposal_id: apply_review(proposal_id, "approve"),
            inputs=[proposals], outputs=review_outputs,
        )
        reject.click(
            lambda proposal_id: apply_review(proposal_id, "reject"),
            inputs=[proposals], outputs=review_outputs,
        )
        undo.click(
            lambda proposal_id: apply_review(proposal_id, "undo"),
            inputs=[proposals], outputs=review_outputs,
        )
    return demo


def main() -> None:
    parser = argparse.ArgumentParser(description="启动宿舍 Agent 本机 Gradio 聊天附加入口")
    parser.add_argument("--db", default=None, help="SQLite 路径。可用 :memory: 开临时空库")
    args = parser.parse_args()

    store = Storage(args.db or default_database_path(), check_same_thread=False)
    provider, note = try_load_local_retrieval_provider()
    service = LocalChatService(store, provider, note)
    demo = build_app(service)
    try:
        demo.launch(server_name="127.0.0.1", share=False, inbrowser=False)
    finally:
        service.close()
        store.close()


if __name__ == "__main__":
    main()
