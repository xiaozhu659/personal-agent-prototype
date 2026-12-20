"""Tkinter desktop UI for the local dorm-agent baseline."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk

from core import ASKERS, Answer, answer_question
from local_reranker import try_load_local_retrieval_provider
from profile_fields import (
    ANSWER_KINDS, CATEGORIES, CONFIDENCES, EXPRESSION_KINDS, MATERIAL_KINDS,
    SCENE, SENSITIVITIES, STATUSES, USER, Entry,
)
from storage import Proposal, Storage
from retrieval import VectorRetrievalUnavailable
from profile_feedback import FeedbackSession


def default_database_path() -> str:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    folder = base / "DormAgent"
    folder.mkdir(parents=True, exist_ok=True)
    return str(folder / "profile.sqlite3")


class DormAgentApp(tk.Tk):
    def __init__(self, database_path: str | None = None):
        super().__init__()
        self.title("宿舍 Agent 本机基线")
        self.geometry("1180x760")
        self.minsize(950, 600)
        self.store = Storage(database_path or default_database_path())
        self.retrieval_provider, self.retrieval_note = try_load_local_retrieval_provider()
        self.active_id = ""
        self.proposal_id = ""
        self.last_answer: Answer | None = None
        self.feedback_session: FeedbackSession | None = None
        self._build()
        self.refresh_entries()
        self.refresh_proposals()
        self.protocol("WM_DELETE_WINDOW", self._close)

    def _build(self) -> None:
        tabs = ttk.Notebook(self)
        self.tabs = tabs
        tabs.pack(fill="both", expand=True, padx=8, pady=8)
        self.profile_tab = ttk.Frame(tabs, padding=8)
        self.answer_tab = ttk.Frame(tabs, padding=8)
        self.proposal_tab = ttk.Frame(tabs, padding=8)
        self.feedback_tab = ttk.Frame(tabs, padding=8)
        self.permission_tab = ttk.Frame(tabs, padding=8)
        tabs.add(self.profile_tab, text="画像")
        tabs.add(self.answer_tab, text="检索与答复")
        tabs.add(self.feedback_tab, text="本人补充")
        tabs.add(self.proposal_tab, text="变更提议")
        tabs.add(self.permission_tab, text="许可状态")
        self._build_profile_tab()
        self._build_answer_tab()
        self._build_proposal_tab()
        self._build_feedback_tab()
        self._build_permission_tab()

    def _build_profile_tab(self) -> None:
        self.profile_tab.columnconfigure(0, weight=1)
        self.profile_tab.columnconfigure(1, weight=2)
        self.profile_tab.rowconfigure(0, weight=1)
        left = ttk.Frame(self.profile_tab)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right = ttk.Frame(self.profile_tab)
        right.grid(row=0, column=1, sticky="nsew")
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.entry_tree = ttk.Treeview(left, columns=("content", "status", "category"),
                                       show="headings", selectmode="browse")
        self.entry_tree.heading("content", text="内容")
        self.entry_tree.heading("status", text="状态")
        self.entry_tree.heading("category", text="类别")
        self.entry_tree.column("content", width=260)
        self.entry_tree.column("status", width=100, stretch=False)
        self.entry_tree.column("category", width=90, stretch=False)
        self.entry_tree.grid(row=0, column=0, sticky="nsew")
        self.entry_tree.bind("<<TreeviewSelect>>", self._select_entry)
        scroll = ttk.Scrollbar(left, orient="vertical", command=self.entry_tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.entry_tree.configure(yscrollcommand=scroll.set)
        buttons = ttk.Frame(left)
        buttons.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(buttons, text="新增", command=self.new_entry).pack(side="left")
        ttk.Button(buttons, text="保存", command=self.save_entry).pack(side="left", padx=4)
        ttk.Button(buttons, text="逐条确认", command=self.confirm_entry).pack(side="left")
        ttk.Button(buttons, text="删除", command=self.delete_entry).pack(side="left", padx=4)

        self.vars: dict[str, tk.StringVar] = {}
        self.entry_tabs = ttk.Notebook(right)
        self.entry_tabs.pack(fill="both", expand=True)
        claim = ttk.Frame(self.entry_tabs, padding=10)
        source = ttk.Frame(self.entry_tabs, padding=10)
        audit = ttk.Frame(self.entry_tabs, padding=10)
        for panel, name in ((claim, "条目与范围"), (source, "来源与证据"), (audit, "修改历史")):
            panel.columnconfigure(1, weight=1)
            self.entry_tabs.add(panel, text=name)
        self._form_row(claim, 0, "编号", "id", readonly=True)
        self.content_text = tk.Text(claim, height=4, wrap="word")
        self._widget_row(claim, 1, "内容或待确认事项", self.content_text)
        self._form_row(claim, 2, "类别", "category", CATEGORIES)
        self._form_row(claim, 3, "状态", "status", STATUSES)
        self._form_row(claim, 4, "作答情况", "answer_kind", ANSWER_KINDS)
        self._form_row(claim, 5, "适用场景", "scene")
        self._form_row(claim, 6, "触发条件（可空）", "condition")
        self._form_row(claim, 7, "适用截止（YYYY-MM-DD）", "valid_until")
        self.one_off_var = tk.BooleanVar()
        ttk.Checkbutton(claim, text="仅记录一次经历", variable=self.one_off_var).grid(
            row=8, column=1, sticky="w", pady=3,
        )
        self._form_row(claim, 9, "修改或确认理由", "reason")
        ttk.Label(claim, text="以「尚未知晓」保存时，只填待确认事项。改动已确认的内容或范围后，须重新确认。",
                  wraplength=420).grid(row=10, column=0, columnspan=2, sticky="w", pady=8)
        self._form_row(source, 0, "来源类型", "source_type")
        self._form_row(source, 1, "本机来源编号", "source_ref")
        self._form_row(source, 2, "证据范围", "source_scope")
        self._form_row(source, 3, "资料处理", "material_kind", MATERIAL_KINDS)
        self._form_row(source, 4, "置信度", "confidence", CONFIDENCES)
        self._form_row(source, 5, "敏感级别", "sensitivity", SENSITIVITIES)
        self._form_row(source, 6, "表达来源类型", "expression_kind", EXPRESSION_KINDS)
        self._form_row(source, 7, "记录时间", "recorded_at", readonly=True)
        self._form_row(source, 8, "最近确认时间", "last_confirmed_at", readonly=True)
        ttk.Label(source, text="只填写来源编号与证据范围。涉及他人的资料，先询问被测用户，再在本机去识别。",
                  wraplength=420).grid(row=9, column=0, columnspan=2, sticky="w", pady=8)

        self.history_tree = ttk.Treeview(
            audit, columns=("time", "actor", "action", "reason"), show="headings", height=7,
            selectmode="browse",
        )
        for key, title, width in (("time", "时间", 175), ("actor", "操作者", 85),
                                  ("action", "操作", 90), ("reason", "理由", 160)):
            self.history_tree.heading(key, text=title)
            self.history_tree.column(key, width=width, stretch=key == "reason")
        self.history_tree.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.history_tree.bind("<<TreeviewSelect>>", self._show_history_event)
        self.history_detail = tk.Text(audit, state="disabled", wrap="word", height=8)
        self.history_detail.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(8, 0))
        audit.rowconfigure(1, weight=1)
        self.history_events = {}

    def _form_row(self, parent: ttk.Frame, row: int, label: str, key: str,
                  values: tuple[str, ...] | None = None, readonly: bool = False) -> None:
        var = tk.StringVar()
        self.vars[key] = var
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=2)
        if values:
            widget = ttk.Combobox(parent, textvariable=var, values=values, state="readonly")
        else:
            widget = ttk.Entry(parent, textvariable=var, state="readonly" if readonly else "normal")
        widget.grid(row=row, column=1, sticky="ew", pady=2)

    @staticmethod
    def _widget_row(parent: ttk.Frame, row: int, label: str, widget: tk.Widget) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="nw", pady=2)
        widget.grid(row=row, column=1, sticky="ew", pady=2)

    @staticmethod
    def _show_text(widget: tk.Text, value: str) -> None:
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", value)
        widget.configure(state="disabled")

    def _build_answer_tab(self) -> None:
        self.answer_tab.columnconfigure(0, weight=1)
        self.answer_tab.rowconfigure(2, weight=1)
        controls = ttk.Frame(self.answer_tab)
        controls.grid(row=0, column=0, sticky="ew")
        ttk.Label(controls, text="发问者").pack(side="left")
        self.asker_var = tk.StringVar(value="室友（对方）")
        ttk.Combobox(controls, textvariable=self.asker_var, values=ASKERS,
                     state="readonly", width=16).pack(side="left", padx=6)
        ttk.Button(controls, text="生成模拟答复", command=self.run_answer).pack(side="left")
        ttk.Button(controls, text="预览室友可见文字", command=self.show_roommate_preview).pack(side="left", padx=6)
        ttk.Label(controls, text="本次触发条件（可选）").pack(side="left", padx=(12, 5))
        self.active_condition = ttk.Entry(controls, width=23)
        self.active_condition.pack(side="left")
        self.question_text = tk.Text(self.answer_tab, height=5, wrap="word")
        self.question_text.grid(row=1, column=0, sticky="ew", pady=6)
        split = ttk.Panedwindow(self.answer_tab, orient="horizontal")
        split.grid(row=2, column=0, sticky="nsew")
        reply_frame = ttk.Labelframe(split, text="模拟代理答复", padding=6)
        evidence_frame = ttk.Labelframe(split, text="本机依据 · 供被测用户核对", padding=6)
        split.add(reply_frame, weight=1)
        split.add(evidence_frame, weight=1)
        reply_frame.rowconfigure(0, weight=1)
        reply_frame.columnconfigure(0, weight=1)
        self.reply_text = tk.Text(reply_frame, wrap="word", state="disabled")
        self.reply_text.grid(row=0, column=0, sticky="nsew")
        self.followup_var = tk.StringVar()
        ttk.Label(reply_frame, textvariable=self.followup_var, wraplength=450).grid(
            row=1, column=0, sticky="ew", pady=(6, 0)
        )
        self.evidence_tree = ttk.Treeview(
            evidence_frame, columns=("id", "status", "confidence", "scope", "source"),
            show="headings", selectmode="browse",
        )
        for key, title, width in (("id", "编号", 114), ("status", "状态", 76), ("confidence", "置信度", 62),
                                  ("scope", "适用范围", 220), ("source", "来源引用", 140)):
            self.evidence_tree.heading(key, text=title)
            self.evidence_tree.column(key, width=width, stretch=key == "scope")
        self.evidence_tree.grid(row=0, column=0, sticky="nsew")
        yscroll = ttk.Scrollbar(evidence_frame, orient="vertical", command=self.evidence_tree.yview)
        yscroll.grid(row=0, column=1, sticky="ns")
        xscroll = ttk.Scrollbar(evidence_frame, orient="horizontal", command=self.evidence_tree.xview)
        xscroll.grid(row=1, column=0, sticky="ew")
        self.evidence_tree.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
        self.evidence_details = tk.Text(evidence_frame, height=5, wrap="word", state="disabled")
        self.evidence_details.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        self.evidence_tree.bind("<<TreeviewSelect>>", self._show_evidence)
        evidence_frame.rowconfigure(0, weight=1)
        evidence_frame.columnconfigure(0, weight=1)
        self.answer_note = tk.StringVar()
        ttk.Label(self.answer_tab, textvariable=self.answer_note).grid(row=3, column=0,
                                                                       sticky="w", pady=4)
        ttk.Button(self.answer_tab, text="回复追问或更正画像", command=self.open_feedback).grid(
            row=4, column=0, sticky="w",
        )

    def _build_feedback_tab(self) -> None:
        self.feedback_tab.columnconfigure(1, weight=1)
        self.feedback_tab.rowconfigure(0, weight=1)
        self.feedback_context = tk.Text(self.feedback_tab, height=8, wrap="word", state="disabled")
        self.feedback_context.grid(row=0, column=0, columnspan=2, sticky="nsew")
        ttk.Label(self.feedback_tab, text="本人回复原话").grid(row=1, column=0, sticky="nw", pady=6)
        self.feedback_reply = tk.Text(self.feedback_tab, height=4, wrap="word")
        self.feedback_reply.grid(row=1, column=1, sticky="ew", pady=6)
        ttk.Label(
            self.feedback_tab,
            text="发送后会继续当前事件，并自动生成一条待审核画像候选。候选保留你的原话，"
                 "仅在批准后写入画像。",
            wraplength=1000,
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=6)
        actions = ttk.Frame(self.feedback_tab)
        actions.grid(row=3, column=0, columnspan=2, sticky="ew", pady=8)
        ttk.Button(actions, text="发送回复并继续", command=self.continue_feedback).pack(side="left")
        ttk.Button(actions, text="清除本次补充", command=self.discard_feedback).pack(side="left")
        self.feedback_note = tk.StringVar(value="先在检索与答复中完成一次问答。")
        ttk.Label(self.feedback_tab, textvariable=self.feedback_note, wraplength=1000).grid(
            row=4, column=0, columnspan=2, sticky="w",
        )

    def open_feedback(self) -> None:
        if self.feedback_session is None:
            messagebox.showinfo("本人补充", "请先完成一次问答。")
            return
        turn = self.feedback_session.turn
        self._show_text(self.feedback_context, self._feedback_description({
            "question": turn.question, "answer": turn.answer, "follow_up": turn.follow_up,
            "evidence_ids": turn.evidence_ids, "inferences": turn.inferences,
            "profile_version": turn.profile_version,
        }))
        self.tabs.select(self.feedback_tab)
        self.feedback_note.set("此处只接收本人的普通交流补充。私人自答、评分材料与正式留出答案继续隔离。")

    @staticmethod
    def _feedback_description(source: dict) -> str:
        parts = [f"原事件\n{source['question']}", f"原回答\n{source['answer']}"]
        if source.get("evidence_ids"):
            parts.append("当时使用的依据编号\n" + "、".join(source["evidence_ids"]))
        if source.get("inferences"):
            parts.append("未确认推测\n" + "\n".join(source["inferences"]))
        if source.get("follow_up"):
            parts.append("原追问\n" + source["follow_up"])
        if source.get("reply"):
            parts.append("本人回复原话\n" + source["reply"])
        if source.get("condition"):
            parts.append("候选初始范围\n" + source["condition"])
        if source.get("target_before"):
            parts.append("提议创建时的旧内容\n" + source["target_before"]["content"])
        parts.append(f"回答时本机审计版本 {source['profile_version']}")
        return "\n\n".join(parts)

    def _record_feedback(self) -> FeedbackSession:
        if self.feedback_session is None:
            raise ValueError("请先完成一次问答")
        self.feedback_session.record_reply(self.feedback_reply.get("1.0", "end"), actor=USER)
        return self.feedback_session

    def continue_feedback(self) -> None:
        try:
            session = self._record_feedback()
            if self.retrieval_provider is None:
                raise ValueError(self.retrieval_note)
            result = session.continue_current(embedding_provider=self.retrieval_provider)
            proposal_id = session.propose_for_review(actor=USER)
            proposal = self.store.get_proposal(proposal_id)
            self._show_text(self.feedback_context, self._feedback_description({
                "question": session.turn.question, "answer": session.turn.answer,
                "follow_up": session.turn.follow_up, "evidence_ids": session.turn.evidence_ids,
                "inferences": session.turn.inferences,
                "profile_version": session.turn.profile_version, "reply": session.reply,
                "condition": proposal.condition,
            }) + "\n\n本次补充后的答复 · 本机模板\n" + result.reply
                + ("\n\n后续追问\n" + result.follow_up if result.follow_up else ""))
            self.refresh_proposals(proposal_id)
            self.tabs.select(self.proposal_tab)
            self.proposal_tabs.select(0)
            self.feedback_note.set(
                "当前事件已继续处理，并已自动建立待审核候选。"
                "候选尚未进入画像，请在变更提议中批准或驳回。"
            )
        except Exception as error:
            messagebox.showerror("无法继续回答", str(error))

    def discard_feedback(self) -> None:
        self.feedback_reply.delete("1.0", "end")
        if self.feedback_session:
            self.feedback_session.reply = ""
            turn = self.feedback_session.turn
            self._show_text(self.feedback_context, self._feedback_description({
                "question": turn.question, "answer": turn.answer, "follow_up": turn.follow_up,
                "evidence_ids": turn.evidence_ids, "inferences": turn.inferences,
                "profile_version": turn.profile_version,
            }))
        self.feedback_note.set("已清除内存中的补充。已整理的候选可在变更提议中驳回或删除。")

    def _build_proposal_tab(self) -> None:
        self.proposal_tab.columnconfigure(0, weight=1)
        self.proposal_tab.columnconfigure(1, weight=2)
        self.proposal_tab.rowconfigure(0, weight=1)
        left = ttk.Frame(self.proposal_tab)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.proposal_tree = ttk.Treeview(left, columns=("content", "review", "entry_status"),
                                          show="headings", selectmode="browse")
        self.proposal_tree.heading("content", text="候选内容")
        self.proposal_tree.heading("review", text="审核")
        self.proposal_tree.heading("entry_status", text="候选状态")
        self.proposal_tree.column("content", width=200)
        self.proposal_tree.column("review", width=65, stretch=False)
        self.proposal_tree.column("entry_status", width=80, stretch=False)
        self.proposal_tree.grid(row=0, column=0, sticky="nsew")
        self.proposal_tree.bind("<<TreeviewSelect>>", self._select_proposal)
        actions = ttk.Frame(left)
        actions.grid(row=1, column=0, sticky="ew", pady=8)
        ttk.Button(actions, text="手工新建", command=self.new_proposal).pack(side="left")
        ttk.Button(actions, text="保存", command=self.save_proposal).pack(side="left", padx=4)
        ttk.Button(actions, text="逐条批准", command=self.approve_proposal).pack(side="left")
        ttk.Button(actions, text="驳回", command=self.reject_proposal).pack(side="left", padx=4)
        ttk.Button(actions, text="删除提议", command=self.delete_proposal).pack(side="left")
        feedback_actions = ttk.Frame(left)
        feedback_actions.grid(row=2, column=0, sticky="ew")
        ttk.Button(feedback_actions, text="回看反馈来源", command=self.show_feedback_source).pack(side="left")
        ttk.Button(feedback_actions, text="撤销反馈批准", command=self.undo_feedback).pack(side="left", padx=4)

        right = ttk.Frame(self.proposal_tab)
        right.grid(row=0, column=1, sticky="nsew")
        self.proposal_vars: dict[str, tk.StringVar] = {}
        self.proposal_widgets: dict[str, ttk.Widget] = {}
        self.proposal_tabs = ttk.Notebook(right)
        self.proposal_tabs.pack(fill="both", expand=True)
        claim = ttk.Frame(self.proposal_tabs, padding=10)
        source = ttk.Frame(self.proposal_tabs, padding=10)
        for panel, name in ((claim, "候选与范围"), (source, "来源与证据")):
            panel.columnconfigure(1, weight=1)
            self.proposal_tabs.add(panel, text=name)
        self._proposal_row(claim, 0, "提议编号", "id", readonly=True)
        ttk.Label(claim, text="候选内容").grid(row=1, column=0, sticky="nw", pady=3)
        self.proposal_content = tk.Text(claim, height=4, wrap="word")
        self.proposal_content.grid(row=1, column=1, sticky="ew", pady=3)
        self._proposal_row(claim, 2, "目标条目（空为新增）", "target_entry_id", ("",))
        self._proposal_row(claim, 3, "类别", "category", CATEGORIES)
        self._proposal_row(claim, 4, "适用场景", "scene")
        self._proposal_row(claim, 5, "触发条件（可空）", "condition")
        self._proposal_row(claim, 6, "适用截止（YYYY-MM-DD）", "valid_until")
        self._proposal_row(claim, 7, "作答情况", "answer_kind", ANSWER_KINDS)
        self.proposal_one_off = tk.BooleanVar()
        ttk.Checkbutton(claim, text="仅记录一次经历", variable=self.proposal_one_off).grid(
            row=8, column=1, sticky="w",
        )
        self._proposal_row(claim, 9, "审核理由（可选）", "reason")
        self._proposal_row(source, 0, "来源类型", "source_type")
        self._proposal_row(source, 1, "本机来源编号", "source_ref")
        self._proposal_row(source, 2, "证据范围", "source_scope")
        self._proposal_row(source, 3, "资料处理", "material_kind", MATERIAL_KINDS)
        self._proposal_row(source, 4, "置信度", "confidence", ("中", "低", "未评估"))
        self._proposal_row(source, 5, "敏感级别", "sensitivity", SENSITIVITIES)
        self._proposal_row(source, 6, "表达来源类型", "expression_kind", EXPRESSION_KINDS)
        self.proposal_review_var = tk.StringVar(value="待审核")
        ttk.Label(claim, text="审核状态").grid(row=10, column=0, sticky="w", pady=3)
        ttk.Label(claim, textvariable=self.proposal_review_var).grid(row=10, column=1, sticky="w")

    def _proposal_row(self, parent: ttk.Frame, row: int, label: str, key: str,
                      values: tuple[str, ...] | None = None, readonly: bool = False) -> None:
        var = tk.StringVar()
        self.proposal_vars[key] = var
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=3)
        if values:
            widget = ttk.Combobox(parent, textvariable=var, values=values, state="readonly")
        else:
            widget = ttk.Entry(parent, textvariable=var, state="readonly" if readonly else "normal")
        widget.grid(row=row, column=1, sticky="ew", pady=3)
        self.proposal_widgets[key] = widget

    def _build_permission_tab(self) -> None:
        ttk.Label(self.permission_tab, text="外部生成许可", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        self.global_permission = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            self.permission_tab, text="外部生成总开关", variable=self.global_permission,
            state="disabled",
        ).pack(anchor="w", pady=(10, 6))
        self.point_permissions: dict[int, tk.BooleanVar] = {}
        for point, label in ((1, "外部点 1：整理画像候选（本阶段不调用）"),
                             (4, "外部点 4：生成模拟答复（仅测试假适配器）"),
                             (5, "外部点 5：生成画像提议（仅测试假适配器）")):
            var = tk.BooleanVar(value=False)
            self.point_permissions[point] = var
            ttk.Checkbutton(
                self.permission_tab, text=label, variable=var,
                state="disabled",
            ).pack(anchor="w", pady=3)
        ttk.Label(self.permission_tab, text="外部点 2、3 不调用。", padding=(0, 10, 0, 2)).pack(anchor="w")
        ttk.Label(
            self.permission_tab,
            text="外部服务与数据范围待用户确认。这里只显示本机许可状态。",
            wraplength=800,
        ).pack(anchor="w", pady=4)
        self.database_label = ttk.Label(self.permission_tab, text="")
        self.database_label.pack(anchor="w", pady=12)
        self._refresh_permissions()

    def refresh_entries(self, select_id: str = "") -> None:
        for iid in self.entry_tree.get_children():
            self.entry_tree.delete(iid)
        for entry in self.store.list_entries():
            self.entry_tree.insert("", "end", iid=entry.id,
                                   values=(entry.content, entry.status, entry.category))
        self._refresh_targets()
        if select_id and self.entry_tree.exists(select_id):
            self.entry_tree.selection_set(select_id)
            self.entry_tree.focus(select_id)
            self._load_entry(select_id)
        else:
            self.active_id = ""
            self._clear_form()

    def _clear_form(self) -> None:
        for key, var in self.vars.items():
            var.set("")
        self.vars["status"].set("尚未知晓")
        self.vars["category"].set("事实")
        self.vars["scene"].set(SCENE)
        self.vars["confidence"].set("未评估")
        self.vars["sensitivity"].set("低")
        self.vars["last_confirmed_at"].set("未确认")
        self.vars["expression_kind"].set("不适用")
        self.vars["answer_kind"].set("有描述")
        self.vars["material_kind"].set(MATERIAL_KINDS[0])
        self.one_off_var.set(False)
        self.content_text.delete("1.0", "end")
        self._load_history("")

    def _select_entry(self, _event: tk.Event | None = None) -> None:
        selected = self.entry_tree.selection()
        if selected:
            self._load_entry(selected[0])

    def _load_entry(self, entry_id: str) -> None:
        entry = self.store.get_entry(entry_id)
        if entry is None:
            return
        self.active_id = entry_id
        for key, value in asdict(entry).items():
            if key in self.vars:
                self.vars[key].set(value)
        self.vars["reason"].set("")
        self.one_off_var.set(bool(entry.one_off))
        self.content_text.delete("1.0", "end")
        self.content_text.insert("1.0", entry.content)
        self._load_history(entry_id)

    def _load_history(self, entry_id: str) -> None:
        for iid in self.history_tree.get_children():
            self.history_tree.delete(iid)
        self.history_events.clear()
        self._show_text(self.history_detail, "")
        names = {"created": "新增", "updated": "修改", "user_confirmed": "本人确认",
                 "proposal_approved": "本人批准提议"}
        for row in self.store.history_for(entry_id):
            event_id = str(row["event_id"])
            self.history_events[event_id] = row
            self.history_tree.insert("", "end", iid=event_id, values=(
                row["occurred_at"], row["actor"], names.get(row["action"], row["action"]), row["reason"],
            ))

    def _show_history_event(self, _event: tk.Event | None = None) -> None:
        selected = self.history_tree.selection()
        if selected and selected[0] in self.history_events:
            row = self.history_events[selected[0]]
            parts = []
            for field, label in (("before_json", "修改前"), ("after_json", "修改后")):
                snapshot = json.loads(row[field]) if row[field] else None
                if snapshot:
                    entry = Entry(**snapshot)
                    parts.append(f"{label} · {entry.status} · {entry.category}\n"
                                 f"{entry.content}\n{entry.scope}\n"
                                 f"{entry.source_type} · {entry.source_ref} · {entry.source_scope}")
            self._show_text(self.history_detail, "\n\n".join(parts))

    def new_entry(self) -> None:
        self.active_id = ""
        self.entry_tree.selection_remove(self.entry_tree.selection())
        self._clear_form()
        self.entry_tabs.select(0)

    def _entry_from_form(self) -> Entry:
        existing = self.store.get_entry(self.active_id) if self.active_id else None
        return Entry(
            id=self.active_id,
            content=self.content_text.get("1.0", "end").strip(),
            category=self.vars["category"].get(), status=self.vars["status"].get(),
            source_type=self.vars["source_type"].get().strip(),
            source_ref=self.vars["source_ref"].get().strip(),
            recorded_at=(existing.recorded_at if existing else ""),
            scene=self.vars["scene"].get().strip(),
            condition=self.vars["condition"].get().strip(),
            confidence=self.vars["confidence"].get(),
            sensitivity=self.vars["sensitivity"].get(),
            last_confirmed_at=(existing.last_confirmed_at if existing else "未确认"),
            expression_kind=self.vars["expression_kind"].get(),
            source_scope=self.vars["source_scope"].get().strip(),
            valid_until=self.vars["valid_until"].get().strip(),
            answer_kind=self.vars["answer_kind"].get(),
            material_kind=self.vars["material_kind"].get(),
            one_off=self.one_off_var.get(),
        )

    def save_entry(self) -> None:
        reason = self.vars["reason"].get().strip() or "手工编辑"
        try:
            entry = self._entry_from_form()
            if self.active_id:
                old = self.store.get_entry(self.active_id)
                if old == entry:
                    messagebox.showinfo("画像", "没有可保存的变化。")
                    return
                self.store.update_entry(entry, USER, reason)
                saved_id = entry.id
            else:
                saved_id = self.store.add_entry(entry, USER, reason)
            self.refresh_entries(saved_id)
            self._clear_answer()
        except Exception as error:
            messagebox.showerror("无法保存", str(error))

    def confirm_entry(self) -> None:
        if not self.active_id:
            messagebox.showinfo("画像", "请先选择一个条目。")
            return
        saved = self.store.get_entry(self.active_id)
        if saved is None or saved != self._entry_from_form():
            messagebox.showinfo("画像", "请先保存当前编辑，再确认已保存的条目。")
            return
        reason = self.vars["reason"].get().strip()
        if not reason:
            messagebox.showinfo("画像", "请填写确认理由。")
            return
        if messagebox.askyesno("逐条确认", f"确认 {saved.id} 的内容和范围？\n\n{saved.content}\n{saved.scope}"):
            try:
                self.store.confirm_entry(self.active_id, USER, reason)
                self.refresh_entries(self.active_id)
                self._clear_answer()
            except Exception as error:
                messagebox.showerror("无法确认", str(error))

    def delete_entry(self) -> None:
        if not self.active_id:
            messagebox.showinfo("画像", "请先选择一个条目。")
            return
        if messagebox.askyesno("删除画像", "删除当前条目及其正文历史？此操作只保留必要删除记录。"):
            try:
                self.store.delete_entry(self.active_id, USER)
                self.refresh_entries()
                self.refresh_proposals()
                self._clear_answer()
            except Exception as error:
                messagebox.showerror("无法删除", str(error))

    def run_answer(self) -> None:
        question = self.question_text.get("1.0", "end").strip()
        if not question:
            return
        self._clear_answer()
        if self.retrieval_provider is None:
            messagebox.showerror(
                "本地画像检索不可用",
                f"{self.retrieval_note}。本次未改用关键词检索。",
            )
            self.answer_note.set(f"{self.retrieval_note} · 本次未执行检索")
            return
        try:
            result = answer_question(
                self.store, question, self.asker_var.get(),
                active_condition=self.active_condition.get().strip(),
                embedding_provider=self.retrieval_provider,
            )
        except VectorRetrievalUnavailable as error:
            note = f"Qwen 本地支持性检索不可用：{error}。本次未改用关键词检索。"
            self.answer_note.set(note)
            messagebox.showerror("本地画像检索不可用", note)
            return
        self.last_answer = result
        self.feedback_session = FeedbackSession.from_answer(
            self.store, question, result, active_condition=self.active_condition.get().strip(),
        )
        self._show_text(self.reply_text, result.reply)
        self.followup_var.set(result.follow_up)
        detail = result.validation_note or "本机模板"
        self.answer_note.set(
            f"{self.retrieval_note} · {detail} · 发问者 {self.asker_var.get()}"
            f" · 画像审计版本 {self.feedback_session.turn.profile_version}"
        )
        if not result.evidence:
            self._show_text(self.evidence_details, "本次未使用画像依据。")
        for item in result.evidence:
            self.evidence_tree.insert("", "end", iid=item.id, values=(
                item.id, item.status, item.confidence, item.scope, item.source_ref,
            ))

    def _clear_answer(self) -> None:
        self.last_answer = None
        self.feedback_session = None
        self.discard_feedback()
        self._show_text(self.feedback_context, "")
        self._show_text(self.reply_text, "")
        self._show_text(self.evidence_details, "")
        self.answer_note.set("")
        self.followup_var.set("")
        for iid in self.evidence_tree.get_children():
            self.evidence_tree.delete(iid)

    def _show_evidence(self, _event: tk.Event | None = None) -> None:
        selected = self.evidence_tree.selection()
        if selected and self.last_answer:
            for item in self.last_answer.evidence:
                if item.id == selected[0]:
                    entry = self.store.get_entry(item.id)
                    self._show_text(self.evidence_details,
                                    f"{item.id} · {item.status} · 置信度 {item.confidence}\n"
                                    f"{item.scope}\n本机引用 {item.source_ref}\n"
                                    + (entry.content if entry else "该条目当前已不存在，请重新问答。"))
                    break

    def show_roommate_preview(self) -> None:
        if self.last_answer is not None:
            messagebox.showinfo("室友可见文字预览 · 供本人核对", self.last_answer.roommate_text)

    def refresh_proposals(self, select_id: str = "") -> None:
        for iid in self.proposal_tree.get_children():
            self.proposal_tree.delete(iid)
        for proposal in self.store.list_proposals():
            self.proposal_tree.insert("", "end", iid=proposal.id, values=(
                proposal.content, proposal.review_status, proposal.entry_status,
            ))
        self._refresh_targets()
        if select_id and self.proposal_tree.exists(select_id):
            self.proposal_tree.selection_set(select_id)
            self.proposal_tree.focus(select_id)
            self._load_proposal(select_id)
        else:
            self.proposal_id = ""
            self._clear_proposal_form()

    def _refresh_targets(self) -> None:
        choices = ("",) + tuple(entry.id for entry in self.store.list_entries())
        self.proposal_widgets["target_entry_id"].configure(values=choices)

    def new_proposal(self) -> None:
        self.proposal_tree.selection_remove(self.proposal_tree.selection())
        self._clear_proposal_form()
        self.proposal_tabs.select(0)

    def _clear_proposal_form(self) -> None:
        self.proposal_id = ""
        self.proposal_content.delete("1.0", "end")
        for key, var in self.proposal_vars.items():
            var.set("")
        self.proposal_vars["category"].set("典型选择")
        self.proposal_vars["confidence"].set("未评估")
        self.proposal_vars["sensitivity"].set("低")
        self.proposal_vars["expression_kind"].set("不适用")
        self.proposal_vars["answer_kind"].set("有描述")
        self.proposal_vars["material_kind"].set(MATERIAL_KINDS[0])
        self.proposal_vars["source_type"].set("手工提议")
        self.proposal_vars["scene"].set(SCENE)
        self.proposal_widgets["target_entry_id"].configure(state="readonly")
        self.proposal_one_off.set(False)
        self.proposal_review_var.set("待审核")

    def _select_proposal(self, _event: tk.Event | None = None) -> None:
        selected = self.proposal_tree.selection()
        if selected:
            self._load_proposal(selected[0])

    def _load_proposal(self, proposal_id: str) -> None:
        proposal = self.store.get_proposal(proposal_id)
        if proposal is None:
            return
        self.proposal_id = proposal_id
        for key, value in asdict(proposal).items():
            if key in self.proposal_vars:
                self.proposal_vars[key].set(value)
        self.proposal_widgets["target_entry_id"].configure(state="disabled")
        self.proposal_vars["reason"].set("")
        self.proposal_one_off.set(bool(proposal.one_off))
        self.proposal_content.delete("1.0", "end")
        self.proposal_content.insert("1.0", proposal.content)
        self.proposal_review_var.set(proposal.review_status)

    def _proposal_from_form(self) -> Proposal:
        current = self.store.get_proposal(self.proposal_id) if self.proposal_id else None
        return Proposal(
            id=self.proposal_id,
            target_entry_id=self.proposal_vars["target_entry_id"].get().strip(),
            content=self.proposal_content.get("1.0", "end").strip(),
            category=self.proposal_vars["category"].get(),
            source_type=self.proposal_vars["source_type"].get().strip(),
            source_ref=self.proposal_vars["source_ref"].get().strip(),
            scene=self.proposal_vars["scene"].get().strip(),
            condition=self.proposal_vars["condition"].get().strip(),
            confidence=self.proposal_vars["confidence"].get(),
            sensitivity=self.proposal_vars["sensitivity"].get(),
            expression_kind=self.proposal_vars["expression_kind"].get(),
            entry_status="模型推断",
            review_status=current.review_status if current else "待审核",
            created_at=current.created_at if current else "",
            decided_at=current.decided_at if current else "未处理",
            source_scope=self.proposal_vars["source_scope"].get().strip(),
            valid_until=self.proposal_vars["valid_until"].get().strip(),
            answer_kind=self.proposal_vars["answer_kind"].get(),
            material_kind=self.proposal_vars["material_kind"].get(),
            one_off=self.proposal_one_off.get(),
            target_revision=current.target_revision if current else 0,
        )

    def save_proposal(self) -> None:
        try:
            proposal = self._proposal_from_form()
            if self.proposal_id:
                reason = self.proposal_vars["reason"].get().strip() or "逐条编辑提议"
                self.store.edit_proposal(proposal, USER, reason)
                saved_id = proposal.id
            else:
                saved_id = self.store.create_proposal(proposal.as_entry(), proposal.target_entry_id, actor=USER)
            self.refresh_proposals(saved_id)
        except Exception as error:
            messagebox.showerror("无法保存提议", str(error))

    def approve_proposal(self) -> None:
        if not self.proposal_id:
            return
        saved = self.store.get_proposal(self.proposal_id)
        if saved is None or saved != self._proposal_from_form():
            messagebox.showinfo("提议", "请先保存编辑，再批准已保存的候选。")
            return
        reason = self.proposal_vars["reason"].get().strip() or "本人批准已核对的画像候选"
        if messagebox.askyesno(
            "逐条批准", f"批准 {saved.id} 并写入画像？\n\n{saved.content}\n{saved.as_entry().scope}",
        ):
            try:
                entry_id = self.store.approve_proposal(saved.id, USER, reason)
                self.refresh_entries(entry_id)
                self.refresh_proposals(saved.id)
                self._clear_answer()
            except Exception as error:
                messagebox.showerror("无法批准", str(error))

    def reject_proposal(self) -> None:
        if not self.proposal_id:
            return
        reason = self.proposal_vars["reason"].get().strip() or "本人驳回画像候选"
        if messagebox.askyesno("驳回提议", "驳回当前选中的这一条？"):
            try:
                self.store.reject_proposal(self.proposal_id, USER, reason)
                self.refresh_proposals(self.proposal_id)
            except Exception as error:
                messagebox.showerror("无法驳回", str(error))

    def show_feedback_source(self) -> None:
        source = self.store.feedback_source(self.proposal_id)
        messagebox.showinfo(
            "反馈来源 · 仅供本人核对",
            self._feedback_description(source) if source else "当前提议没有追问反馈来源。",
        )

    def undo_feedback(self) -> None:
        reason = self.proposal_vars["reason"].get().strip() or "本人撤销先前批准的追问候选"
        if not self.proposal_id:
            messagebox.showinfo("撤销批准", "请选择已批准的反馈提议。")
            return
        if messagebox.askyesno("撤销反馈批准", "恢复批准前的画像状态？后续已有变更时会停止撤销。"):
            try:
                self.store.undo_feedback_approval(self.proposal_id, USER, reason)
                self.refresh_entries()
                self.refresh_proposals(self.proposal_id)
                self._clear_answer()
            except Exception as error:
                messagebox.showerror("无法撤销", str(error))

    def delete_proposal(self) -> None:
        if self.proposal_id and messagebox.askyesno(
            "删除提议", "删除当前提议的正文、来源和历史快照？\n"
            "若已撤销新增画像，也会清理该条目的历史及关联候选。",
        ):
            try:
                self.store.delete_proposal(self.proposal_id, USER)
                self.refresh_proposals()
            except Exception as error:
                messagebox.showerror("无法删除提议", str(error))

    def _refresh_permissions(self) -> None:
        state = self.store.permissions()
        self.global_permission.set(state.get("external_enabled", False))
        for point, var in self.point_permissions.items():
            var.set(state.get(f"point_{point}", False))
        path = self.store.db.execute("PRAGMA database_list").fetchone()[2]
        self.database_label.configure(text=f"本机数据库：{path}")

    def _close(self) -> None:
        self.store.close()
        self.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="启动宿舍 Agent 本机原型")
    parser.add_argument("--db", help="SQLite 路径。可用 :memory: 开一个临时空库")
    DormAgentApp(parser.parse_args().db).mainloop()
