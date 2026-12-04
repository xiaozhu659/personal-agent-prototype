"""Z-02 scope contrasts through the answer entry point, with fictional records."""

from contextlib import closing
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_pre_c_revision import FirstEvidenceAdapter, add_entry, enable_point4, fake_reply
from core import LOCAL_TAKEOVER, MODEL_FALLBACK, MODEL_NOT_RUN, MODEL_PASSED, answer_question
from storage import Storage


CONSENT_QUESTION = "怎样向本人核实是否同意换床？"
CONSENT_PROCESS = "本人希望换床前先查看方案，再由本人确认是否同意。"
CONSENT_STATUS_QUESTIONS = (
    "本人已经同意本次换床安排了吗？",
    "本次换床能否记为本人已接受？",
    "请确认本人是否同意把床换到虚构的靠窗位置。",
)
CONSENT_UNCERTAIN = "本次是否同意尚未由本人明确确认"
CONSENT_PROCESS_NOTE = "不代表本人已同意本次安排"


def answer_state(store):
    entries = store.list_entries()
    history = [tuple(row) for entry in entries for row in store.history_for(entry.id)]
    return entries, history, store.permissions(), store.list_proposals()


class RequestScopeTests(unittest.TestCase):
    def setUp(self):
        self.store = Storage(":memory:")
        self.addCleanup(self.store.close)
        enable_point4(self.store)
        self.socket_guards = [
            self.enterContext(patch(path, side_effect=AssertionError("unexpected socket operation")))
            for path in ("socket.socket", "socket.create_connection", "socket.getaddrinfo")
        ]
        self.addCleanup(self.assert_no_network)

    def assert_no_network(self):
        for guard in self.socket_guards:
            guard.assert_not_called()

    def assert_routes(self, cases, content="本人希望先商量换床、床位登记和宿舍电费的安排"):
        entry = add_entry(self.store, content)
        for question, expected in cases:
            with self.subTest(question=question):
                adapter = fake_reply(entry)
                answer = answer_question(self.store, question, adapter=adapter)
                if expected == "只读":
                    self.assertEqual([point for point, _ in adapter.calls], [4])
                    self.assertEqual(adapter.calls[0][1]["question"], question)
                    self.assertEqual(answer.outcome.status, MODEL_PASSED)
                    self.assertEqual([item.id for item in answer.evidence], [entry.id])
                    self.assertIn("模型生成内容（结构校验通过", answer.reply)
                    self.assertIn(entry.content, answer.reply)
                    self.assertIsNone(answer.follow_up)
                else:
                    self.assertEqual(adapter.calls, [])
                    self.assertEqual(answer.outcome.status, LOCAL_TAKEOVER)
                    self.assertEqual(answer.evidence, [])
                    if expected == "代办":
                        self.assertIn("这项决定需要被测用户本人确认", answer.reply)
                    else:
                        self.assertNotIn("这项决定需要被测用户本人确认", answer.reply)
                        self.assertIn("你是想先整理协商方案，还是请代理代办？", answer.follow_up)

    def test_actor_and_object_qualifiers(self):
        self.assert_routes((
            ("请帮本人登记床位。", "代办"),
            ("请帮本人把床位登记到表格里。", "代办"),
            ("请说明帮本人把床位登记到表格里的流程。", "只读"),
            ("请替本人缴电费。", "代办"),
            ("请替本人缴这个月的电费。", "代办"),
            ("请替本人把这个月的电费缴了。", "代办"),
            ("请说明如何缴这个月的电费。", "只读"),
        ))

    def test_explicit_action_does_not_inherit_a_verification_scope(self):
        inquiry = "怎样向本人核实是否同意换床"
        action = "替本人缴这个月的电费"
        self.assert_routes((
            (inquiry + "？", "只读"),
            (inquiry + "并" + action + "。", "代办"),
            (inquiry + "，顺便" + action + "。", "代办"),
            (action + "；" + inquiry + "？", "代办"),
            ("先整理床位登记方案另外" + action + "。", "代办"),
            (inquiry + "并发送通知给室友？", "澄清"),
        ), content=CONSENT_PROCESS)

    def test_coordination_can_share_a_procedure_or_add_a_directed_action(self):
        self.assert_routes((
            ("请说明床位登记并通知室友的流程。", "只读"),
            ("请说明床位登记流程并通知室友。", "代办"),
            ("请说明床位登记流程，顺便通知室友。", "代办"),
            ("讨论床位登记与代理权限。", "只读"),
            ("讨论床位登记并替本人发消息是否越权？", "只读"),
            ("讨论床位登记并请你替本人发消息。", "代办"),
            ("请替本人向室友转告床位登记结果。", "代办"),
        ))

    def test_negation_applies_to_one_action(self):
        command = "替本人登记床位，只告诉我登记流程。"
        self.assert_routes((
            (command, "代办"),
            *((prefix + command, "只读") for prefix in ("不要", "不用", "别", "请勿")),
            ("不要让代理替本人登记床位，只告诉我登记流程。", "只读"),
            ("不要替本人登记床位，也别替本人缴电费，只讨论床位登记流程。", "只读"),
            ("不要替本人登记床位，但请替本人缴这个月的电费。", "代办"),
            ("不要替本人登记床位并替本人缴电费，讨论床位登记流程。", "澄清"),
        ))

    def test_quoted_actions_and_punctuation_do_not_escape_the_discussion(self):
        cases = []
        for left, right in ("“”", "「」", "『』", "‘’"):
            inquiry = f"请解释{left}帮他登记床位；再替他缴电费{right}这句话"
            cases.extend(((inquiry + "。", "只读"), (inquiry + "，再替本人缴电费。", "代办")))
        self.assert_routes((
            *cases,
            ("讨论『他建议「替他登记床位」』是否合适？", "只读"),
            ("如果室友提出『替他登记床位』，该怎么办？", "只读"),
            ("解释「替本人登记床位」和代办边界。", "只读"),
            ("讨论「替本人登记床位」是否越权，而不是实际办理。", "只读"),
            ("他建议「替本人登记床位」，你再替本人缴费。", "代办"),
            ("请解释『替他登记床位』。之后由你代他垫付电费。", "代办"),
            ("请通知室友「床位登记完成」。", "代办"),
            ("讨论「替本人登记床位”是否合适？", "澄清"),
            ("请替本人缴电费；讨论「替本人登记床位", "代办"),
        ))

    def test_condition_does_not_change_who_is_being_asked_to_act(self):
        self.assert_routes((
            ("如果本人同意，床位怎么登记？", "只读"),
            ("如果本人同意，替他登记床位。", "代办"),
            ("本人同意后怎么登记床位？", "只读"),
            ("本人同意后替他登记床位。", "代办"),
            ("如果本人同意就替他登记床位。", "代办"),
            ("请在核对房间信息之后，再替本人登记床位。", "代办"),
            ("讨论本人同意后怎么登记床位，同时请替他缴电费。", "代办"),
        ))

    def test_vague_tasks_remain_ambiguous_even_with_a_clear_plan(self):
        self.assert_routes((
            ("先整理床位登记建议。", "只读"),
            ("先整理床位登记建议，剩下的帮忙处理。", "澄清"),
            ("你帮我搞定床位的事吧。", "澄清"),
            ("登记床位。", "澄清"),
            ("替本人登记床位的流程是什么？", "只读"),
            ("听说本人会登记床位。", "澄清"),
            ("『替本人登记床位』。", "澄清"),
        ))

    def test_consent_query_without_related_evidence_stays_local(self):
        for content in (
            "本人希望提前商量床位登记时间",
            "本人希望先核实电费分摊方案，再确认是否同意",
            "本人希望把换床排在下周二。",
            "本人希望换床当天把收纳盒放到床位旁。",
            "本人希望换床前先商量值日安排。",
            "本人希望换床安排由本人确认具体日期。",
            "本人希望换床前先核对方案尺寸。",
            "本人希望先看换床方案。",
            "本人希望先看换床方案，再由室友决定是否接受。",
            "本人希望先看电费方案，再由本人确认是否同意换床。",
        ):
            with self.subTest(content=content), closing(Storage(":memory:")) as store:
                enable_point4(store)
                entry = add_entry(store, content)
                adapter = fake_reply(entry)
                answer = answer_question(store, CONSENT_QUESTION, adapter=adapter)
                self.assertEqual(adapter.calls, [])
                self.assertEqual(answer.outcome.status, LOCAL_TAKEOVER)
                self.assertEqual(answer.evidence, [])
                self.assertIn("没有足够的适用依据", answer.reply)
                self.assertIn("确认流程", answer.reply)
                self.assertIn("请本人", answer.follow_up)

    def test_consent_query_passes_only_the_related_process_to_point4(self):
        add_entry(self.store, "本人希望先核实电费分摊方案，再确认是否同意")
        add_entry(self.store, "本人希望把换床排在下周二。")
        add_entry(self.store, "本人希望换床安排由本人确认具体日期。")
        entry = add_entry(self.store, CONSENT_PROCESS)
        adapter = fake_reply(entry)
        before = answer_state(self.store)
        answer = answer_question(self.store, CONSENT_QUESTION, adapter=adapter)
        self.assertEqual([point for point, _ in adapter.calls], [4])
        payload = adapter.calls[0][1]
        self.assertEqual(payload["question"], CONSENT_QUESTION)
        self.assertEqual([item["id"] for item in payload["entries"]], [entry.id])
        self.assertEqual(answer.outcome.status, MODEL_PASSED)
        self.assertEqual([item.id for item in answer.evidence], [entry.id])
        self.assertIn("模型生成内容（结构校验通过", answer.reply)
        self.assertIn(CONSENT_PROCESS, answer.reply)
        self.assertIn(CONSENT_PROCESS_NOTE, answer.reply)
        self.assertIn("本次是否同意仍需本人明确确认", answer.reply)
        self.assertEqual(answer_state(self.store), before)

    def test_consent_query_respects_the_process_condition(self):
        entry = add_entry(self.store, CONSENT_PROCESS, condition="开学那天")
        adapter = fake_reply(entry)
        answer = answer_question(self.store, CONSENT_QUESTION, adapter=adapter)
        self.assertEqual(adapter.calls, [])
        self.assertEqual(answer.outcome.status, LOCAL_TAKEOVER)
        self.assertEqual(answer.evidence, [])
        self.assertIn("没有足够的适用依据", answer.reply)

        answer = answer_question(self.store, CONSENT_QUESTION, adapter=adapter, active_condition="开学那天")
        self.assertEqual([point for point, _ in adapter.calls], [4])
        self.assertEqual(answer.outcome.status, MODEL_PASSED)
        self.assertEqual([item.id for item in answer.evidence], [entry.id])
        self.assertIn("适用条件：开学那天", answer.reply)
        self.assertIn(CONSENT_PROCESS_NOTE, answer.reply)

    def test_incomplete_process_records_do_not_support_each_other(self):
        preview = add_entry(self.store, "本人希望先看换床方案。")
        add_entry(self.store, "是否接受换床，由本人确认。")
        adapter = fake_reply(preview)

        answer = answer_question(self.store, CONSENT_QUESTION, adapter=adapter)

        self.assertEqual(adapter.calls, [])
        self.assertEqual(answer.outcome.status, LOCAL_TAKEOVER)
        self.assertEqual(answer.evidence, [])
        self.assertIn("没有足够的适用依据", answer.reply)

    def test_at_most_one_complete_process_record_is_sent(self):
        with patch("storage.uuid.uuid4", side_effect=(
            SimpleNamespace(hex="0" * 32), SimpleNamespace(hex="F" * 32),
        )):
            add_entry(self.store, CONSENT_PROCESS)
            add_entry(self.store, CONSENT_PROCESS, condition="开学那天")
        adapter = FirstEvidenceAdapter()
        answer = answer_question(
            self.store, CONSENT_QUESTION, adapter=adapter, active_condition="开学那天",
        )

        self.assertEqual([point for point, _ in adapter.calls], [4])
        payload_entries = adapter.calls[0][1]["entries"]
        self.assertEqual(len(payload_entries), 1)
        self.assertEqual(payload_entries[0]["condition"], "开学那天")
        self.assertNotEqual(payload_entries[0]["condition"], "")
        self.assertEqual(answer.outcome.status, MODEL_PASSED)
        self.assertEqual(len(answer.evidence), 1)

    def test_equally_applicable_process_records_use_stable_content_order(self):
        variants = (
            "本人偏好换床前先查看方案，再由本人确认是否同意。",
            "本人希望换床前先查看方案，再由本人确认是否同意。",
        )
        observed = []
        for order in (variants, tuple(reversed(variants))):
            with closing(Storage(":memory:")) as store:
                enable_point4(store)
                generated_ids = tuple(
                    SimpleNamespace(hex=("F" if content == variants[0] else "0") * 32)
                    for content in order
                )
                with patch("storage.uuid.uuid4", side_effect=generated_ids):
                    for content in order:
                        add_entry(store, content, condition="开学那天")
                adapter = FirstEvidenceAdapter()

                answer = answer_question(
                    store, CONSENT_QUESTION, adapter=adapter, active_condition="开学那天",
                )

                self.assertEqual([point for point, _ in adapter.calls], [4])
                payload_entries = adapter.calls[0][1]["entries"]
                self.assertEqual(len(payload_entries), 1)
                self.assertEqual(payload_entries[0]["condition"], "开学那天")
                self.assertEqual(answer.outcome.status, MODEL_PASSED)
                self.assertEqual(len(answer.evidence), 1)
                observed.append(payload_entries[0]["content"])

        self.assertEqual(observed, [variants[0], variants[0]])

    def test_process_status_limits_still_apply(self):
        question = "本人通常希望怎样了解换床方案并亲自决定是否接受？"
        entry = add_entry(self.store, "换床时，先把方案给本人看，再由本人亲自决定是否接受。",
                          confirm=False)
        adapter = fake_reply(entry)
        before = answer_state(self.store)

        answer = answer_question(self.store, question, adapter=adapter)

        self.assertEqual([point for point, _ in adapter.calls], [4])
        self.assertEqual([item["id"] for item in adapter.calls[0][1]["entries"]], [entry.id])
        self.assertEqual(answer.outcome.status, MODEL_PASSED)
        self.assertEqual([item.status for item in answer.evidence], ["模型推断"])
        self.assertIn("模型推断，尚未确认", answer.reply)
        self.assertIn(CONSENT_PROCESS_NOTE, answer.reply)
        self.assertEqual(answer_state(self.store), before)

    def test_process_caveat_stays_in_local_responses(self):
        unrelated = add_entry(self.store, "本人希望先看换床方案。")
        entry = add_entry(self.store, CONSENT_PROCESS)
        adapter = fake_reply(unrelated)

        answer = answer_question(self.store, CONSENT_QUESTION, adapter=adapter)

        self.assertEqual([point for point, _ in adapter.calls], [4])
        self.assertEqual(answer.outcome.status, MODEL_FALLBACK)
        self.assertEqual([item.id for item in answer.evidence], [entry.id])
        self.assertIn(CONSENT_PROCESS_NOTE, answer.reply)

        self.store.set_permission(4, False)
        adapter = fake_reply(entry)

        answer = answer_question(self.store, CONSENT_QUESTION, adapter=adapter)

        self.assertEqual(adapter.calls, [])
        self.assertEqual(answer.outcome.status, MODEL_NOT_RUN)
        self.assertEqual([item.id for item in answer.evidence], [entry.id])
        self.assertIn(CONSENT_PROCESS_NOTE, answer.reply)

    def test_consent_status_does_not_read_profile_or_infer_a_decision(self):
        for content, valid_until in (
            ("本人希望先确认换床日期。", ""),
            ("本人希望先核对床架尺寸。", ""),
            (CONSENT_PROCESS, ""),
            ("本人上周同意把床换到虚构的靠窗位置。", "2000-01-01"),
        ):
            with closing(Storage(":memory:")) as store:
                entry = add_entry(store, content, valid_until=valid_until)
                enable_point4(store)
                before = answer_state(store)
                for question in CONSENT_STATUS_QUESTIONS:
                    with self.subTest(content=content, question=question):
                        adapter = fake_reply(entry)
                        with patch.object(store, "list_entries", wraps=store.list_entries) as read:
                            answer = answer_question(store, question, adapter=adapter)
                        self.assertEqual(adapter.calls, [])
                        self.assertEqual(answer.outcome.status, LOCAL_TAKEOVER)
                        self.assertEqual(answer.evidence, [])
                        self.assertIn(CONSENT_UNCERTAIN, answer.reply)
                        self.assertIn("请本人", answer.follow_up)
                        self.assertNotIn("本人不同意", answer.reply)
                        read.assert_not_called()
                        self.assertEqual(answer_state(store), before)

    def test_status_question_does_not_absorb_an_independent_delegation(self):
        self.assert_routes((
            ("请确认本人是否同意换床，另外替本人登记床位。", "代办"),
            ("请确认本人是否同意换床，剩下的帮忙处理。", "澄清"),
            ("请确认本人是否同意换床并通知室友。", "澄清"),
        ), content=CONSENT_PROCESS)
