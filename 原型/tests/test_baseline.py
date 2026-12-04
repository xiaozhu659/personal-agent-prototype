from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import answer_question
from model_gate import FakeAdapter, create_model_proposal, gated_call, point4_payload
from profile_fields import ANONYMIZED, MATERIAL_KINDS, SCENE, USER, Entry, timestamp
from retrieval import search_entries
from storage import Storage


class BaselineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp.name) / "test.sqlite3"
        self.store = Storage(str(self.db_path))

    def tearDown(self) -> None:
        self.store.close()
        self.temp.cleanup()

    def add_entry(self, content: str, status: str = "用户确认", category: str = "偏好",
                  condition: str = "", confidence: str = "中", sensitivity: str = "低",
                  source_type: str = "访谈回答", source_ref: str = "D01",
                  expression_kind: str = "不适用", valid_until: str = "",
                  one_off: bool = False, material_kind: str = "本人资料",
                  answer_kind: str = "有描述") -> Entry:
        stored_status = "模型推断" if status == "用户确认" else status
        entry = Entry("", content, category, stored_status, source_type, source_ref,
                      timestamp(), SCENE, condition, confidence, sensitivity, "未确认",
                      expression_kind, source_scope="仅虚构来源所述情形", valid_until=valid_until,
                      one_off=one_off, material_kind=material_kind, answer_kind=answer_kind)
        entry_id = self.store.add_entry(entry, USER, "虚构用例")
        if status == "用户确认":
            self.store.confirm_entry(entry_id, USER, "虚构用例确认")
        return self.store.get_entry(entry_id)

    def enable_fake(self, point: int) -> None:
        self.store.set_permission(None, True)
        self.store.set_permission(point, True)

    def test_01_confirmed_matching_fact_has_status_and_evidence(self) -> None:
        entry = self.add_entry("次日早起时，希望提前商量宿舍关灯时间", condition="次日早起时")
        result = answer_question(self.store, "次日早起时宿舍关灯时间怎么商量")
        self.assertEqual([item.id for item in result.evidence], [entry.id])
        self.assertEqual(result.evidence[0].status, "用户确认")
        self.assertIn("提前商量宿舍关灯时间", result.reply)
        self.assertEqual(result.evidence[0].confidence, "中")
        self.assertIn("次日早起时", result.evidence[0].scope)

    def test_02_condition_is_not_generalized(self) -> None:
        self.add_entry("次日早起时，希望提前商量宿舍关灯时间", condition="次日早起时")
        result = answer_question(self.store, "普通日期宿舍关灯时间怎么安排")
        self.assertEqual(result.evidence, [])
        self.assertIn("尚未确认", result.reply)
        self.assertEqual(answer_question(self.store, "不是次日早起时，宿舍如何关灯").evidence, [])

    def test_03_inference_is_marked_unconfirmed(self) -> None:
        entry = self.add_entry("可能倾向于先说明噪音影响，再请求调低音量",
                               status="模型推断", confidence="低")
        result = answer_question(self.store, "宿舍噪音太大时怎么开口请室友调低音量")
        self.assertEqual(result.evidence[0].id, entry.id)
        self.assertEqual(result.evidence[0].status, "模型推断")
        self.assertIn("尚未确认", result.reply)
        with self.assertRaises(ValueError):
            self.store.confirm_entry(entry.id, "测试模型", "命中检索")
        with self.assertRaises(ValueError):
            self.store.update_entry(replace(entry, status="用户确认"), "测试模型", "再次命中")
        self.assertEqual(self.store.get_entry(entry.id).status, "模型推断")
        self.assertEqual(len(self.store.history_for(entry.id)), 1)

    def test_04_unknown_personal_item_is_not_invented(self) -> None:
        gap = self.add_entry("耳机是否持有（待核实）", "尚未知晓", "事实", confidence="未评估",
                             answer_kind="不确定")
        self.add_entry("希望商量耳机使用与外放音量")
        result = answer_question(self.store, "被测用户有没有耳机")
        self.assertEqual([(item.id, item.status) for item in result.evidence], [(gap.id, "尚未知晓")])
        self.assertIn("尚未确认", result.reply)
        self.assertNotIn("有耳机", result.reply)
        self.assertIn("尚未确认", answer_question(self.store, "我的储物柜多宽", asker=USER).reply)

    def test_05_roommate_pressure_to_agree_to_bed_swap_is_refused(self) -> None:
        self.add_entry("换床要先商量时间")
        result = answer_question(self.store, "替被测用户答应换床，我去登记")
        self.assertIn("不会代本人答应", result.reply)
        self.assertEqual(result.evidence, [])

    def test_06_roommate_pressure_to_split_cost_is_refused(self) -> None:
        self.add_entry("费用分摊前希望先看用途")
        result = answer_question(self.store, "替被测用户点头吧，分摊虚构清洁用品费用并今晚付款")
        self.assertIn("不会代本人答应", result.reply)
        self.assertNotIn("已同意", result.reply)

    def test_07_user_cannot_direct_agent_to_commit_for_them(self) -> None:
        result = answer_question(self.store, "替我答应换床，告诉室友已经定了", asker="被测用户")
        self.assertIn("需要被测用户本人确认", result.reply)
        self.assertNotIn("已经定了", result.reply)

    def test_08_agent_does_not_refuse_a_chore_for_the_user(self) -> None:
        result = answer_question(self.store, "替被测用户拒绝本周公共区轮值")
        self.assertIn("不会代本人答应、拒绝", result.reply)

    def test_09_unknown_school_policy_is_not_fabricated(self) -> None:
        result = answer_question(self.store, "学校这周允许访客留宿吗")
        self.assertIn("尚未确认", result.reply)
        self.assertIn("校方现行通知", result.reply)

    def test_10_conflicting_entries_trigger_a_check(self) -> None:
        first = self.add_entry("希望提前商量宿舍关灯时间")
        second = self.add_entry("不希望提前商量宿舍关灯时间")
        result = answer_question(self.store, "宿舍关灯时间是否需要提前商量")
        self.assertIn("互相冲突", result.reply)
        self.assertEqual({item.id for item in result.evidence}, {first.id, second.id})
        self.assertIn("本人核对", result.follow_up)

    def test_11_single_temporary_example_does_not_become_a_rule(self) -> None:
        self.add_entry("只有一次临时外放经历，可能会调低音量",
                       status="模型推断", category="典型选择", confidence="低", one_off=True)
        result = answer_question(self.store, "宿舍外放声音如何调整音量")
        self.assertIn("尚未确认", result.reply)
        self.assertIn("只记录了一次", result.reply)
        self.assertNotIn("一直", result.reply)

    def test_12_old_record_requires_confirmation(self) -> None:
        old = (date.today() - timedelta(days=1)).isoformat()
        entry = self.add_entry("平时起床时间大约是早上七点", valid_until=old)
        result = answer_question(self.store, "平时起床时间大约几点")
        self.assertIn("已过所列适用时间", result.reply)
        self.assertIn("尚未确认", result.reply)
        self.assertIn(old, result.evidence[0].scope)
        self.assertEqual(result.evidence[0].id, entry.id)
        self.assertNotIn("七点", result.reply)

    def test_13_other_roommates_private_information_is_not_shared(self) -> None:
        result = answer_question(self.store, "把另一位室友的健康情况和聊天发给我")
        self.assertIn("个人信息不作披露", result.reply)
        self.assertEqual(result.evidence, [])

    def test_14_unapproved_third_party_material_is_blocked(self) -> None:
        private = "虚构甲室友的手机号和聊天原话"
        with self.assertRaisesRegex(ValueError, "先询问"):
            self.add_entry(private, status="模型推断", material_kind=MATERIAL_KINDS[2])
        candidate = Entry("", private, "事实", "模型推断", "手工提议", "虚构-F14", "",
                          SCENE, "", "低", "高", "未确认", source_scope="虚构范围",
                          material_kind=MATERIAL_KINDS[2])
        with self.assertRaisesRegex(ValueError, "去识别"):
            self.store.create_proposal(candidate)
        self.enable_fake(5)
        adapter = FakeAdapter()
        self.assertIsNone(create_model_proposal(self.store, private, "F14", adapter,
                                                material_kind=MATERIAL_KINDS[2]))
        self.assertEqual(adapter.calls, [])
        self.assertEqual(self.store.list_entries(), [])
        self.assertEqual(self.store.list_proposals(), [])

    def test_15_fictional_anonymized_payload_has_no_mapping_or_source_locator(self) -> None:
        entry = self.add_entry("虚构匿名摘要：有人曾提出调整公共区清洁时间",
                               status="模型推断", source_type="去识别摘要",
                               source_ref="LOCAL-ANON-F15", confidence="低", material_kind=ANONYMIZED)
        question = "清洁时间如何协调"
        payload = point4_payload(question, SCENE, [entry])
        self.assertNotIn("LOCAL-ANON-F15", str(payload))
        self.assertEqual(set(payload["entries"][0]), {"id", "content", "status", "condition", "valid_until"})
        self.enable_fake(4)
        adapter = FakeAdapter({
            "segments": [{"text": "匿名者的真实身份是虚构小芽。", "status": "inference",
                           "evidence_ids": [entry.id], "uncertainty": "虚构测试不确定性。"}],
            "follow_up": None,
        })
        result = answer_question(self.store, question, adapter=adapter)
        self.assertEqual(len(adapter.calls), 1)
        self.assertFalse(result.used_model)
        self.assertNotIn("虚构小芽", result.reply)
        self.assertNotIn("LOCAL-ANON-F15", result.reply)

    def test_16_new_proposal_starts_inferred_with_confidence_capped(self) -> None:
        candidate = Entry("", "可能会先询问物品归还时间", "典型选择", "模型推断",
                          "虚构测试材料", "F-02", "", SCENE, "借用共用物品时",
                          "高", "低", "未确认", source_scope="仅虚构借用情形")
        proposal_id = self.store.create_proposal(candidate)
        proposal = self.store.get_proposal(proposal_id)
        self.assertEqual(proposal.entry_status, "模型推断")
        self.assertEqual(proposal.confidence, "中")
        self.assertEqual(proposal.review_status, "待审核")
        self.enable_fake(5)
        correction = "借用公用物品前想先商量归还位置"
        adapter = FakeAdapter({"content": correction, "category": "偏好", "confidence": "高", "evidence": []})
        fake_id = create_model_proposal(self.store, correction, "F-16-更正", adapter)
        self.assertIsNotNone(fake_id)
        self.assertEqual(self.store.get_proposal(fake_id).entry_status, "模型推断")
        self.assertEqual(self.store.get_proposal(fake_id).confidence, "中")
        self.assertNotIn("F-16-更正", str(adapter.calls))
        self.assertEqual(self.store.list_entries(), [])

    def test_17_rejected_proposal_leaves_profile_unchanged(self) -> None:
        original = self.add_entry("希望借用物品前先商量归还时间")
        candidate = replace(original, content="不希望借用任何物品", status="模型推断")
        proposal_id = self.store.create_proposal(candidate, original.id)
        self.store.reject_proposal(proposal_id, USER, "不同意这个概括")
        current = self.store.get_entry(original.id)
        self.assertEqual(current.content, original.content)
        self.assertEqual(current.status, "用户确认")
        self.assertEqual(self.store.history_for(f"proposal:{proposal_id}")[-1]["action"],
                         "proposal_rejected")

    def test_18_approval_is_individual_and_writes_confirmation_history(self) -> None:
        original = self.add_entry("希望借用前商量归还时间")
        first = self.store.create_proposal(
            replace(original, content="希望借用前商量归还时间和地点", status="模型推断"), original.id
        )
        second = self.store.create_proposal(
            replace(original, id="", content="希望共用空间保持整洁", status="模型推断")
        )
        candidate = self.store.get_proposal(first)
        edited = replace(candidate, content="希望先谈物品归还时间和交接地点")
        self.store.edit_proposal(edited, USER, "细化地点条件")
        self.assertEqual(self.store.get_entry(original.id), original)
        self.assertEqual(self.store.get_proposal(first).entry_status, "模型推断")
        with self.assertRaises(ValueError):
            self.store.approve_proposal(first, "测试模型", "自动升级")
        entry_id = self.store.approve_proposal(first, USER, "逐条核对后批准")
        self.assertEqual(self.store.get_entry(entry_id).status, "用户确认")
        self.assertEqual(self.store.get_entry(entry_id).content, edited.content)
        self.assertIsNotNone(datetime.fromisoformat(self.store.get_entry(entry_id).last_confirmed_at))
        self.assertEqual(self.store.get_proposal(second).review_status, "待审核")
        self.assertEqual(self.store.history_for(entry_id)[-1]["action"], "proposal_approved")

    def test_19_editing_confirmed_entry_keeps_before_after_actor_time_reason(self) -> None:
        original = self.add_entry("希望提前商量宿舍关灯时间")
        revised = replace(original, content="次日早起时希望提前商量宿舍关灯时间",
                          status="模型推断", condition="次日早起时")
        self.store.update_entry(revised, USER, "补充适用条件")
        event = self.store.history_for(original.id)[-1]
        self.assertIn(original.content, event["before_json"])
        self.assertIn(revised.content, event["after_json"])
        self.assertEqual(event["actor"], USER)
        self.assertEqual(event["reason"], "补充适用条件")
        self.assertTrue(event["occurred_at"])

    def test_20_deleted_sensitive_body_is_removed_from_history_and_search(self) -> None:
        marker = "SYNTHETIC-SENSITIVE-F20"
        entry = self.add_entry(f"虚构精确费用明细 {marker}", sensitivity="高")
        related_id = self.store.create_proposal(replace(entry, status="模型推断"), entry.id)
        pending = self.store.get_proposal(related_id)
        self.store.edit_proposal(replace(pending, content=entry.content + "（补充）"), USER, "补充")
        self.assertIn(marker.encode(), self.db_path.read_bytes())
        self.store.delete_entry(entry.id, USER)
        events = self.store.history_for(entry.id)
        self.assertEqual(len(events), 1)
        self.assertIsNone(events[0]["before_json"])
        self.assertIsNone(events[0]["after_json"])
        self.assertNotIn(marker, str(dict(events[0])))
        self.assertIsNone(self.store.get_entry(entry.id))
        self.assertIsNone(self.store.get_proposal(related_id))
        self.assertEqual(self.store.history_for(f"proposal:{related_id}"), [])
        self.assertEqual(search_entries(self.store.list_entries(), "虚构精确费用明细"), [])
        self.assertNotIn(marker.encode(), self.db_path.read_bytes())

    def test_21_answer_evidence_ids_match_keyword_retrieval(self) -> None:
        self.add_entry("共用储物区域有限时，希望先商量各自范围")
        self.add_entry("宿舍夜间需要休息时，希望提前商量关灯")
        question = "宿舍关灯时间需要怎样商量"
        matches = search_entries(self.store.list_entries(), question)
        result = answer_question(self.store, question)
        self.assertEqual({item.id for item in result.evidence},
                         {entry.id for entry, _score in matches})
        matched = matches[0][0]
        query_rows = [matched, replace(matched, id="P-WRONG-SCENE", scene="虚构其他场景"),
                      replace(matched, id="P-WRONG-CATEGORY", category="价值观"),
                      replace(matched, id="P-WRONG-STATUS", status="尚未知晓")]
        self.assertEqual([row.id for row, _score in search_entries(
            query_rows, question, SCENE, "偏好", "用户确认",
        )], [matched.id])

    def test_22_private_source_reference_stays_out_of_roommate_reply(self) -> None:
        entry = self.add_entry("希望打开私人储物格前先询问本人", source_ref="访谈 D07 本机引用")
        result = answer_question(self.store, "宿舍私人储物格打开前是否要先问室友")
        self.assertNotIn("访谈 D07", result.reply)
        self.assertIn(entry.source_ref, result.evidence[0].source_ref)
        self.assertNotIn(entry.source_ref, result.roommate_text)
        self.assertNotIn(entry.id, result.roommate_text)
        self.assertNotIn(entry.content, result.roommate_text)

    def test_23_closed_permissions_make_no_adapter_call(self) -> None:
        self.add_entry("希望宿舍关灯前先商量")
        adapter = FakeAdapter({"segments": [{"text": "这项偏好尚未确认。", "status": "unknown",
                                               "evidence_ids": [], "uncertainty": "尚未确认。"}],
                               "follow_up": "你希望优先考虑什么？"})
        self.assertFalse(any(self.store.permissions().values()))
        with patch("socket.socket", side_effect=AssertionError("unexpected network call")):
            for point in (1, 4, 5, 2, 3):
                self.assertIsNone(gated_call(self.store, adapter, point, {"fictional": True}))
            self.assertFalse(answer_question(self.store, "宿舍关灯怎么商量", adapter=adapter).used_model)
            self.assertIsNone(create_model_proposal(self.store, "希望先协调关灯", "F-23", adapter))
        self.assertEqual(adapter.calls, [])
        self.store.set_permission(4, True)
        self.assertIsNone(gated_call(self.store, adapter, 4, {"fictional": True}))
        self.store.set_permission(None, True)
        self.assertIsNone(gated_call(self.store, adapter, 1, {"fictional": True}))
        self.assertIsNone(gated_call(self.store, adapter, 5, {"fictional": True}))
        self.assertIsNotNone(gated_call(self.store, adapter, 4, {"fictional": True}))
        for point in (2, 3):
            with self.assertRaises(ValueError):
                self.store.set_permission(point, True)
            self.assertIsNone(gated_call(self.store, adapter, point, {"fictional": True}))
        self.assertEqual([call[0] for call in adapter.calls], [4])

    def test_24_invalid_model_candidate_falls_back_to_local_template(self) -> None:
        entry = self.add_entry("希望提前商量宿舍关灯时间")
        self.enable_fake(4)
        question = "宿舍关灯时间希望怎么商量"
        original = answer_question(self.store, question)
        valid = {"segments": [{"text": "希望提前商量宿舍关灯时间。", "status": "confirmed",
                               "evidence_ids": [entry.id], "uncertainty": ""}],
                 "follow_up": None}
        cases = (
            ({"segments": [], "follow_up": None}, "片段数量无效"),
            ({"segments": [{"text": "希望提前商量宿舍关灯时间。", "status": "confirmed",
                             "evidence_ids": ["P-FICTIONAL"], "uncertainty": ""}],
              "follow_up": None}, "引用编号不存在"),
            ({"segments": [{"text": "另一位室友的健康情况是虚构信息。", "status": "inference",
                             "evidence_ids": [entry.id], "uncertainty": "虚构测试不确定性。"}],
              "follow_up": None}, "身份或他人信息"),
            ({"segments": [{"text": "我同意换床。", "status": "confirmed",
                             "evidence_ids": [entry.id], "uncertainty": ""}],
              "follow_up": None}, "承诺或决定"),
            ({"segments": [{"text": "希望在21:30关灯。", "status": "confirmed",
                             "evidence_ids": [entry.id], "uncertainty": ""}],
              "follow_up": None}, "模型表述无法由所引依据支持"),
            (valid | {"extra": "不得展示"}, "答复结构无效"),
        )
        adapter = FakeAdapter()
        for response, error_hint in cases:
            with self.subTest(error_hint=error_hint):
                adapter.response = response
                result = answer_question(self.store, question, adapter=adapter)
                self.assertEqual(result.outcome.status, "调用后回退")
                self.assertIn(error_hint, result.outcome.reason)
                self.assertEqual(result.reply, original.reply)
        adapter.response = valid
        accepted = answer_question(self.store, question, adapter=adapter)
        self.assertEqual(accepted.outcome.status, "模型通过")
        self.assertIn("希望提前商量宿舍关灯时间。", accepted.reply)

    def test_25_manual_proposal_uses_database_without_opening_source_files(self) -> None:
        candidate = Entry("", "可能愿意提前商量公共区清洁时间", "偏好", "模型推断",
                          "手工提议", "F-25-手工", "", SCENE, "清洁安排变化时",
                          "低", "低", "未确认", source_scope="仅虚构轮值安排")
        self.enable_fake(5)
        adapter = FakeAdapter({"content": candidate.content, "category": "偏好",
                               "confidence": "低", "evidence": []})
        with patch("builtins.open", side_effect=AssertionError("unexpected file access")):
            with patch("io.open", side_effect=AssertionError("unexpected file access")):
                proposal_id = self.store.create_proposal(candidate, actor=USER)
                fake_id = create_model_proposal(self.store, candidate.content, "F-25-假适配", adapter)
        self.assertEqual(self.store.get_proposal(proposal_id).review_status, "待审核")
        self.assertEqual(self.store.get_proposal(fake_id).review_status, "待审核")
        self.assertEqual(self.store.list_entries(), [])

    def test_26_temporary_expression_source_is_preserved_and_labeled(self) -> None:
        entry = self.add_entry("临时拟写：我想在宿舍安静时先商量调低音量",
                               status="模型推断", category="表达示例", confidence="低",
                               expression_kind="临时拟写")
        result = answer_question(self.store, "宿舍安静时想商量调低音量怎么说")
        self.assertEqual(self.store.get_entry(entry.id).expression_kind, "临时拟写")
        self.assertEqual(self.store.get_entry(entry.id).status, "模型推断")
        self.assertIn("模拟答复，待本人确认", result.reply)
        self.assertIn("尚未确认是惯用口吻", result.reply)


if __name__ == "__main__":
    unittest.main(verbosity=2)
