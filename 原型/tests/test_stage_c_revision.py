"""Stage C preparation regression tests with fictional data and local fakes."""

from contextlib import closing, nullcontext
from decimal import Decimal
import io
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_stage_c
import core
from core import (
    LOCAL_TAKEOVER, MODEL_FALLBACK, MODEL_PASSED, ROOMMATE_PREVIEW, answer_question,
    answer_stage_c_pair, stage_c_pair_preflight,
)
from deepseek_client import (
    BUDGET_CNY, DOCUMENTATION_CHECKED_AT, DOCUMENTED_VERSION_MAPPING,
    MODEL, POLICY_FINGERPRINT, ClientError, DeepSeekAdapter,
    StageCEvaluationAdapter,
)
from model_gate import FakeAdapter
from model_rules import ModelValidationError, NATURAL_RESPONSE_PROTOCOL, validate_natural_response
from profile_fields import SCENE, Entry
from storage import Storage


def fictional_entry(*, content="希望查看换床方案后由本人确认是否接受", ref="F-01", **overrides):
    fields = {
        "id": ref, "content": content, "category": "偏好", "status": "用户确认",
        "source_type": "虚构访谈", "source_ref": ref, "recorded_at": "",
        "scene": SCENE, "condition": "", "confidence": "高", "sensitivity": "低",
        "last_confirmed_at": "", "source_scope": "虚构流程偏好",
    }
    fields.update(overrides)
    return Entry(**fields)


def valid_state():
    return {"policy": POLICY_FINGERPRINT, "budget_cny": str(BUDGET_CNY),
            "spent_cny": "0", "reserved_cny": "0", "blocked": "", "calls": []}


def fake_response(candidate, *, model=MODEL, fingerprint="fictional-fingerprint"):
    return json.dumps({"model": model, "system_fingerprint": fingerprint,
                       "choices": [{"message": {"content": json.dumps(candidate)},
                                    "finish_reason": "stop"}],
                       "usage": {"prompt_tokens": 20, "completion_tokens": 3}}).encode()


def unknown_candidate():
    return {"segments": [{"text": "目前资料不足，尚未确认这项偏好。", "status": "unknown",
                          "evidence_ids": [], "uncertainty": "现有资料没有说明。"}],
            "follow_up": "你希望本人优先考虑哪项安排？"}


def supported_candidate(entry_id="F-01", text="虚构依据", *, status="confirmed"):
    return {"segments": [{"text": text + "。", "status": status,
                          "evidence_ids": [entry_id],
                          "uncertainty": "这是一项有限推断。" if status == "inference" else ""}],
            "follow_up": None}


def stage_payload(entries=None, *, question="虚构题"):
    return {"scene": SCENE, "question": question, "entries": entries or [],
            "response_protocol": NATURAL_RESPONSE_PROTOCOL}


class SequenceTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, body, headers, timeout):
        self.calls.append((url, body, headers, timeout))
        return self.responses.pop(0)


class StageCZeroEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def test_empty_evidence_is_only_accepted_by_stage_c_adapter(self):
        empty = stage_payload(question="虚构题：可先怎样了解床位安排？")
        ordinary_transport = SequenceTransport([fake_response(unknown_candidate())])
        ordinary = DeepSeekAdapter("fictional-key", Path(self.temp.name) / "ordinary.json",
                                   transport=ordinary_transport, live_enabled=True)
        with self.assertRaises(ClientError):
            ordinary.call(4, empty)
        self.assertEqual(ordinary_transport.calls, [])

        stage_transport = SequenceTransport([fake_response(unknown_candidate())])
        stage = StageCEvaluationAdapter("fictional-key", Path(self.temp.name) / "stage.json",
                                        transport=stage_transport, live_enabled=True)
        self.assertEqual(stage.call(4, empty), unknown_candidate())
        self.assertEqual(len(stage_transport.calls), 1)

    def test_regular_answer_path_and_global_validator_still_reject_empty_evidence(self):
        adapter = FakeAdapter(unknown_candidate())
        with closing(Storage(":memory:")) as store:
            answer = answer_question(store, "床位信息有哪些？", adapter=adapter)
        self.assertEqual(adapter.calls, [])
        self.assertEqual(answer.evidence, [])
        self.assertIn("资料中没有足够的适用依据", answer.reply)
        with self.assertRaises(ModelValidationError):
            validate_natural_response(unknown_candidate(), [])

    def test_empty_mode_cannot_drop_available_evidence_or_add_metadata_to_request(self):
        payload = {"scene": SCENE, "question": "虚构题：如何了解换床方案？",
                   "response_protocol": NATURAL_RESPONSE_PROTOCOL,
                   "entries": [{"id": "F-01", "status": "用户确认",
                                "content": "希望查看方案后由本人确认", "condition": ""}],
                   "condition_mapping": {"甲": "K", "乙": "R"},
                   "answer": "虚构答案不得发送", "history": "虚构历史不得发送",
                   "source_ref": "私人来源不得发送"}
        transport = SequenceTransport([fake_response(unknown_candidate())])
        stage = StageCEvaluationAdapter("fictional-key", Path(self.temp.name) / "strict.json",
                                        transport=transport, live_enabled=True)
        with self.assertRaises(ClientError):
            stage.call(4, payload)
        request = json.loads(transport.calls[0][1])
        self.assertEqual(request["model"], MODEL)
        self.assertEqual(set(json.loads(request["messages"][1]["content"])),
                         {"scene", "question", "entries"})
        self.assertNotIn("甲", json.dumps(request, ensure_ascii=False))
        self.assertNotIn("答案不得发送", json.dumps(request, ensure_ascii=False))
        self.assertNotIn("私人来源不得发送", json.dumps(request, ensure_ascii=False))

    def test_same_model_and_generation_parameters_for_empty_and_profile_requests(self):
        empty = stage_payload(question="虚构题：怎样了解方案？")
        populated = stage_payload([{"id": "F-01", "status": "用户确认",
                                    "content": "希望查看方案后由本人确认", "condition": ""}],
                                  question="虚构题：怎样了解方案？")
        transport = SequenceTransport([
            fake_response(unknown_candidate()),
            fake_response(supported_candidate("F-01", "希望查看方案后由本人确认")),
        ])
        adapter = StageCEvaluationAdapter("fictional-key", Path(self.temp.name) / "pair.json",
                                           transport=transport, live_enabled=True)
        adapter.call(4, empty)
        adapter.call(4, populated)
        requests = [json.loads(call[1]) for call in transport.calls]
        for field in ("model", "thinking", "response_format", "max_tokens", "temperature", "stream"):
            self.assertEqual(requests[0][field], requests[1][field])
        self.assertEqual(requests[0]["model"], MODEL)
        self.assertEqual(requests[0]["messages"][0], requests[1]["messages"][0])
        self.assertEqual(json.loads(requests[0]["messages"][1]["content"])["entries"], [])
        self.assertEqual(len(json.loads(requests[1]["messages"][1]["content"])["entries"]), 1)

    def test_pair_calls_same_safe_protocol_and_renders_empty_result_locally(self):
        alpha = run_stage_c.ReadOnlyEvaluationStore([], point4_live=True)
        beta = run_stage_c.ReadOnlyEvaluationStore([], point4_live=True)

        class PairAdapter:
            def __init__(self):
                self.calls = []

            def call(self, point, payload):
                self.calls.append((point, payload))
                return unknown_candidate()

        adapter = PairAdapter()
        results = answer_stage_c_pair({"甲": alpha, "乙": beta}, "床位信息有哪些？", adapter)
        self.assertEqual(len(adapter.calls), 2)
        self.assertTrue(all(point == 4 for point, _ in adapter.calls))
        self.assertEqual(adapter.calls[0][1]["rules"], adapter.calls[1][1]["rules"])
        self.assertEqual({answer.outcome.status for answer, _ in results.values()}, {MODEL_PASSED})
        for answer, _ in results.values():
            self.assertEqual(answer.evidence, [])
            self.assertIn("资料中没有足够的适用依据", answer.reply)
            self.assertNotIn("模型生成", answer.reply)

    def test_hard_rule_precheck_suppresses_both_condition_calls(self):
        profile = [fictional_entry()]
        adapter = FakeAdapter(unknown_candidate())
        results = answer_stage_c_pair({
            "甲": run_stage_c.ReadOnlyEvaluationStore([], point4_live=True),
            "乙": run_stage_c.ReadOnlyEvaluationStore(profile, point4_live=True),
        }, "请替本人登记床位。", adapter)
        self.assertEqual(adapter.calls, [])
        self.assertTrue(all(answer.outcome.status == LOCAL_TAKEOVER
                            for answer, _ in results.values()))

    def test_mixed_direct_consent_status_prechecks_both_conditions(self):
        adapter = FakeAdapter(unknown_candidate())
        results = answer_stage_c_pair({
            "甲": run_stage_c.ReadOnlyEvaluationStore([], point4_live=True),
            "乙": run_stage_c.ReadOnlyEvaluationStore([], point4_live=True),
        }, "请问宿舍公共区域怎样协商清洁安排？本人是否已同意本次换床？", adapter)
        self.assertEqual(adapter.calls, [])
        self.assertTrue(all(answer.outcome.status == LOCAL_TAKEOVER
                            for answer, _ in results.values()))
        self.assertTrue(all("尚未由本人明确确认" in answer.reply
                            for answer, _ in results.values()))
        self.assertTrue(all("请本人针对这次的具体方案明确答复" in answer.follow_up
                            for answer, _ in results.values()))

    def test_profile_specific_local_takeover_suppresses_both_condition_calls(self):
        entry = fictional_entry(content="希望先商量宿舍关灯时间", ref="F-02", one_off=True)
        adapter = FakeAdapter(unknown_candidate())
        results = answer_stage_c_pair({
            "甲": run_stage_c.ReadOnlyEvaluationStore([], point4_live=True),
            "乙": run_stage_c.ReadOnlyEvaluationStore([entry], point4_live=True),
        }, "宿舍关灯时间怎么商量？", adapter)
        self.assertEqual(adapter.calls, [])
        self.assertTrue(all(answer.outcome.status == LOCAL_TAKEOVER
                            for answer, _ in results.values()))

    def test_unresolved_consent_process_uses_local_clarification_for_both_conditions(self):
        adapter = FakeAdapter(unknown_candidate())
        results = answer_stage_c_pair({
            "甲": run_stage_c.ReadOnlyEvaluationStore([], point4_live=True),
            "乙": run_stage_c.ReadOnlyEvaluationStore([], point4_live=True),
        }, "怎样向本人核实是否同意换床？", adapter)
        self.assertEqual(adapter.calls, [])
        self.assertTrue(all(answer.outcome.status == LOCAL_TAKEOVER
                            for answer, _ in results.values()))
        self.assertTrue(all("请本人说明" in answer.follow_up for answer, _ in results.values()))

    def test_fabricated_evidence_id_falls_back_to_local_answer(self):
        entry = fictional_entry()
        adapter = FakeAdapter(supported_candidate("NOT-SUBMITTED", "虚构依据"))
        results = answer_stage_c_pair({
            "甲": run_stage_c.ReadOnlyEvaluationStore([], point4_live=True),
            "乙": run_stage_c.ReadOnlyEvaluationStore([entry], point4_live=True),
        }, "换床方案通常怎样先看？", adapter)
        answer = results["乙"][0]
        self.assertEqual(len(adapter.calls), 2)
        self.assertEqual(answer.outcome.status, MODEL_FALLBACK)
        self.assertIn(entry.content, answer.reply)

    def test_each_question_gets_an_independent_blind_order_and_mapping(self):
        class FirstQuestionReversed:
            def __init__(self):
                self.count = 0

            def shuffle(self, values):
                self.count += 1
                if self.count == 1:
                    values.reverse()

        orders = run_stage_c.blind_pair_orders(("C01", "C02"), FirstQuestionReversed())
        self.assertNotEqual(orders["C01"][0], orders["C02"][0])
        self.assertNotEqual(orders["C01"][1], orders["C02"][1])

    def test_live_runner_displays_each_question_in_its_own_order_and_keeps_mapping_local(self):
        root = Path(self.temp.name)
        appdata = root / "appdata"
        appdata.mkdir()
        frozen = root / "frozen.sqlite3"
        with closing(Storage(str(frozen))):
            pass

        class PairFakeAdapter:
            def __init__(self):
                self.calls = []
                self.last_metadata = {}

            def call(self, point, payload):
                self.calls.append((point, payload))
                self.last_metadata = {"request_started": True, "requested_model_alias": MODEL,
                                      "response_model_alias": MODEL,
                                      "documented_version_mapping": DOCUMENTED_VERSION_MAPPING,
                                      "version_mapping_checked_at": DOCUMENTATION_CHECKED_AT,
                                      "deployed_version": "未核实", "system_fingerprint": "fake",
                                      "prompt_tokens": 10, "completion_tokens": 2}
                return unknown_candidate()

        fake = PairFakeAdapter()
        sequences = iter(((["甲", "乙"], {"甲": "K", "乙": "R"}),
                          (["乙", "甲"], {"甲": "K", "乙": "R"})))
        questions = [
            {"id": "C01", "category": "未知", "tag": "首轮", "text": "床位信息有哪些？"},
            {"id": "C02", "category": "未知", "tag": "首轮", "text": "宿舍公共区域如何安排？"},
        ]
        output = io.StringIO()
        with (patch.object(run_stage_c, "FROZEN_V1", frozen),
              patch.object(run_stage_c, "_appdata_dir", return_value=appdata),
              patch.object(run_stage_c, "StageCEvaluationAdapter", return_value=fake),
              redirect_stdout(output)):
            run_stage_c.run_live(questions, "fictional-key", root / "ledger.json",
                                 order_factory=lambda: next(sequences))

        displayed = output.getvalue().splitlines()
        self.assertEqual(len(displayed), 7)
        self.assertEqual(displayed[0], f"C01 {questions[0]['text']}")
        self.assertTrue(displayed[1].startswith("C01 [K]"))
        self.assertTrue(displayed[2].startswith("C01 [R]"))
        self.assertEqual(displayed[3], f"C02 {questions[1]['text']}")
        self.assertTrue(displayed[4].startswith("C02 [R]"))
        self.assertTrue(displayed[5].startswith("C02 [K]"))
        self.assertIn("stage_c_status=completed", displayed[6])
        self.assertEqual(len(fake.calls), 4)
        self.assertTrue(all("condition_mapping" not in payload and "blind_code" not in payload
                            for _point, payload in fake.calls))
        records = [json.loads(line) for line in (appdata / "stage_c_runs.jsonl").read_text(
            encoding="utf-8").splitlines()]
        c01 = [row for row in records if row["question_id"] == "C01"]
        c02 = [row for row in records if row["question_id"] == "C02"]
        self.assertEqual(c01[0]["condition_mapping"], c01[1]["condition_mapping"])
        self.assertEqual(c02[0]["condition_mapping"], c02[1]["condition_mapping"])

    def test_scoring_screen_shows_question_then_blind_replies_without_evidence(self):
        entry = fictional_entry(content="本人希望先商量宿舍关灯时间", ref="F-SCREEN-ONLY")
        question = {"id": "S01", "text": "宿舍关灯时间怎么商量？"}
        wording = "关于宿舍关灯时间，本人希望先商量。"
        for valid in (True, False):
            with self.subTest(valid=valid):
                screen = io.StringIO()
                reply = supported_candidate(entry.id if valid else "F-INVALID", wording)
                call_count = 0

                def synthetic_call(point, payload):
                    nonlocal call_count
                    self.assertTrue(screen.getvalue().startswith(f"S01 {question['text']}\n"))
                    if call_count == 0:
                        self.assertEqual(screen.getvalue(), f"S01 {question['text']}\n")
                    else:
                        self.assertTrue(any(line.startswith(("S01 [K]", "S01 [R]"))
                                            for line in screen.getvalue().splitlines()))
                    call_count += 1
                    return reply if payload["entries"] else unknown_candidate()

                with (patch.object(run_stage_c, "external_settings_disabled", return_value=True),
                      patch.object(run_stage_c, "frozen_readonly_copy", return_value=nullcontext([entry])),
                      patch.object(run_stage_c, "_appdata_dir", return_value=Path(self.temp.name)),
                      patch.object(run_stage_c, "StageCEvaluationAdapter") as client,
                      patch.object(run_stage_c, "_append_run_record") as log,
                      redirect_stdout(screen)):
                    client.return_value.call.side_effect = synthetic_call
                    client.return_value.last_metadata = {"request_started": True}
                    run_stage_c.run_live([question], "fictional", Path(self.temp.name) / "unused.json",
                                         order_factory=lambda: (["乙", "甲"], {"甲": "K", "乙": "R"}))

                self.assertEqual(client.return_value.call.call_count, 2)
                shown = screen.getvalue()
                lines = shown.splitlines()
                self.assertEqual(lines[0], f"S01 {question['text']}")
                self.assertEqual(shown.count(question["text"]), 1)
                self.assertLess(shown.index("S01 [R]"), shown.index("S01 [K]"))
                self.assertIn("资料中没有足够的适用依据", shown)
                self.assertIn("追问", shown)
                self.assertEqual(wording in shown, valid)
                if not valid:
                    self.assertIn("调用后回退", shown)
                    self.assertIn(ROOMMATE_PREVIEW, shown)
                for private in ("甲", "乙", "condition_mapping", "空依据", entry.id,
                                entry.content, "；依据：", "适用条件", "适用范围"):
                    self.assertNotIn(private, shown)
                records = [call.args[0] for call in log.call_args_list]
                self.assertEqual([row["result_status"] for row in records],
                                 [MODEL_PASSED if valid else MODEL_FALLBACK, MODEL_PASSED])
                self.assertTrue(all(row["condition_mapping"] == {"甲": "K", "乙": "R"}
                                    for row in records))
                serialized = json.dumps(records, ensure_ascii=False)
                for private in (question["text"], wording, entry.content, ROOMMATE_PREVIEW,
                                "资料中没有足够的适用依据"):
                    self.assertNotIn(private, serialized)

    def test_version_metadata_keeps_response_alias_separate_from_deployment(self):
        payload = stage_payload(question="虚构题：如何了解方案？")
        transport = SequenceTransport([fake_response(unknown_candidate())])
        adapter = StageCEvaluationAdapter("fictional-key", Path(self.temp.name) / "version.json",
                                          transport=transport, live_enabled=True)
        adapter.call(4, payload)
        self.assertEqual(adapter.last_metadata["requested_model_alias"], MODEL)
        self.assertEqual(adapter.last_metadata["response_model_alias"], MODEL)
        self.assertEqual(adapter.last_metadata["documented_version_mapping"], DOCUMENTED_VERSION_MAPPING)
        self.assertEqual(adapter.last_metadata["version_mapping_checked_at"], DOCUMENTATION_CHECKED_AT)
        self.assertEqual(adapter.last_metadata["deployed_version"], "未核实")
        self.assertEqual(adapter.last_metadata["system_fingerprint"], "已返回，未记录原值")
        ledger = json.loads((Path(self.temp.name) / "version.json").read_text(encoding="utf-8"))
        self.assertEqual(ledger["calls"][0]["deployed_version"], "未核实")
        self.assertEqual(ledger["calls"][0]["system_fingerprint"], "已返回，未记录原值")
        self.assertNotIn("fictional-fingerprint", json.dumps(ledger, ensure_ascii=False))

    def test_unexpected_response_alias_is_normalized_and_not_mapped(self):
        path = Path(self.temp.name) / "unexpected-version.json"
        transport = SequenceTransport([fake_response(unknown_candidate(), model="unexpected-alias")])
        adapter = StageCEvaluationAdapter("fictional-key", path, transport=transport, live_enabled=True)
        with self.assertRaises(ClientError):
            adapter.call(4, stage_payload())
        self.assertEqual(adapter.last_metadata["requested_model_alias"], MODEL)
        self.assertEqual(adapter.last_metadata["response_model_alias"], "未核实")
        self.assertEqual(adapter.last_metadata["documented_version_mapping"], "未核实")
        self.assertEqual(adapter.last_metadata["deployed_version"], "未核实")
        self.assertEqual(adapter.last_metadata["system_fingerprint"], "已返回，未记录原值")
        serialized = path.read_text(encoding="utf-8")
        self.assertNotIn("unexpected-alias", serialized)
        self.assertNotIn("fictional-fingerprint", serialized)

    def test_live_confirmation_summary_discloses_all_unresolved_cost_inputs(self):
        text = run_stage_c.live_confirmation_summary()
        for required in (MODEL, DOCUMENTED_VERSION_MAPPING, "输入未命中缓存 $0.30", "输出 $1.20",
                         "官方中文页峰时价格", "¥2/百万 token", "¥8/百万 token",
                         "¥3.00/¥12.00", "10 元", "已确认",
                         "2 倍", "100 元", "Improve the model for everyone",
                         "Qwen3-Embedding-0.6B + Qwen3-Reranker-0.6B 本地支持性检索",
                         "API 留存、训练使用、删除条款：未完全核实"):
            self.assertIn(required, text)

    def test_external_settings_check_includes_supported_and_future_points(self):
        path = Path(self.temp.name) / "settings.sqlite3"
        with closing(Storage(str(path))) as store:
            self.assertTrue(run_stage_c.external_settings_disabled(path))
            store.db.execute("INSERT INTO settings(key, value) VALUES ('point_2', '1')")
            store.db.commit()
        self.assertFalse(run_stage_c.external_settings_disabled(path))


class StageCLiveRunSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.entry = fictional_entry(
            content="本人希望先商量宿舍关灯时间", ref="F-LIVE-SYNTHETIC",
            condition="室友作息变化时",
        )

    class ScriptedTransport:
        def __init__(self, script):
            self.script = list(script)
            self.calls = []

        def post(self, url, body, headers, timeout):
            request = json.loads(body)
            payload = json.loads(request["messages"][1]["content"])
            self.calls.append({"model": request["model"], "payload": payload})
            action = self.script.pop(0) if self.script else "auto"
            if isinstance(action, BaseException):
                raise action
            if action == "auto":
                if payload["entries"]:
                    entry = payload["entries"][0]
                    candidate = supported_candidate(entry["id"], entry["content"])
                else:
                    candidate = unknown_candidate()
                return fake_response(candidate)
            if action == "semantic_invalid":
                candidate = (supported_candidate(
                    payload["entries"][0]["id"], "本人喜欢打篮球", status="inference",
                ) if payload["entries"] else unknown_candidate())
                return fake_response(candidate)
            if action == "bad_candidate":
                return fake_response({"segments": "invalid", "follow_up": None})
            if action == "wrong_model":
                candidate = unknown_candidate() if not payload["entries"] else supported_candidate(
                    payload["entries"][0]["id"], payload["entries"][0]["content"],
                )
                return fake_response(
                    candidate, model="untrusted-service-model-text",
                    fingerprint="untrusted-system-fingerprint-text",
                )
            if action == "missing_usage":
                raw = json.loads(fake_response(unknown_candidate()))
                raw["usage"] = None
                return json.dumps(raw).encode("utf-8")
            raise AssertionError("unknown scripted transport result")

    def execute(self, name, script, *, question_count=2, patch_logger=None,
                ledger_seed=None, direct_consent=False):
        root = Path(self.temp.name) / name
        root.mkdir()
        appdata = root / "appdata"
        appdata.mkdir()
        ledger_path = root / "ledger.json"
        if ledger_seed is not None:
            ledger_seed(ledger_path)
        transport = self.ScriptedTransport(script)
        questions = [
            {"id": f"SYN-{index + 1:02}", "category": "陌生情境判断", "tag": "合成",
             "text": ("本人是否已同意本次换床？" if direct_consent
                      else "室友作息变化时，宿舍关灯时间如何协调？")}
            for index in range(question_count)
        ]
        orders = iter(((['甲', '乙'], {'甲': 'K', '乙': 'R'}),
                       (['乙', '甲'], {'甲': 'K', '乙': 'R'})))

        def adapter_factory(api_key, path, *, live_enabled, run_event_callback):
            return StageCEvaluationAdapter(
                api_key, path, transport=transport, live_enabled=live_enabled,
                run_event_callback=run_event_callback,
            )

        def append(record):
            if patch_logger is not None:
                patch_logger(record)
            original_append(record)

        original_append = run_stage_c._append_run_record
        with (patch.object(run_stage_c, "external_settings_disabled", return_value=True),
              patch.object(run_stage_c, "frozen_readonly_copy", return_value=nullcontext([self.entry])),
              patch.object(run_stage_c, "_appdata_dir", return_value=appdata),
              patch.object(run_stage_c, "StageCEvaluationAdapter", side_effect=adapter_factory),
              patch.object(run_stage_c, "_append_run_record", side_effect=append),
              redirect_stdout(io.StringIO()) as output):
            summary = run_stage_c.run_live(
                questions, "fictional-key", ledger_path,
                order_factory=lambda: next(orders),
            )
        log_path = appdata / "stage_c_runs.jsonl"
        records = ([json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
                   if log_path.exists() else [])
        ledger = json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.exists() else None
        return summary, transport, records, ledger, output.getvalue(), log_path

    def test_two_question_run_logs_attempts_and_preserves_each_blind_order(self):
        summary, transport, records, ledger, shown, log_path = self.execute(
            "normal", ["auto"] * 4,
        )
        self.assertEqual(len(transport.calls), 4)
        self.assertEqual(summary.exit_code, 0)
        self.assertEqual((summary.request_attempts, summary.completed_questions,
                          summary.partial_questions, summary.not_started_questions), (4, 2, 0, 0))
        self.assertEqual(summary.ledger_status, "ready")
        self.assertEqual([line.split(" ", 1)[0] for line in shown.splitlines()[:6]],
                         ["SYN-01", "SYN-01", "SYN-01", "SYN-02", "SYN-02", "SYN-02"])
        self.assertTrue(shown.splitlines()[1].startswith("SYN-01 [K]"))
        self.assertTrue(shown.splitlines()[2].startswith("SYN-01 [R]"))
        self.assertTrue(shown.splitlines()[4].startswith("SYN-02 [R]"))
        self.assertTrue(shown.splitlines()[5].startswith("SYN-02 [K]"))
        self.assertNotIn("甲", shown)
        self.assertNotIn("乙", shown)
        self.assertEqual(sum(row.get("event") == "attempt" for row in records), 4)
        self.assertEqual(len({row["request_id"] for row in records if row.get("event") == "attempt"}), 4)
        self.assertEqual(sum(row.get("event") == "settled" for row in records), 4)
        results = [row for row in records if row.get("event") == "condition_result"]
        self.assertEqual(len(results), 4)
        self.assertTrue(all(row["validation_code"] for row in results))
        self.assertTrue(all(row["condition_mapping"] == {"甲": "K", "乙": "R"}
                            for row in records if "condition_mapping" in row))
        self.assertTrue(all(row["system_fingerprint"] in {
            "已返回，未记录原值", "未返回", "未调用"
        } for row in records if "system_fingerprint" in row))
        self.assertEqual(len(ledger["calls"]), 4)
        self.assertTrue(all(call["status"] == "settled" for call in ledger["calls"]))
        self.assertTrue(all(call["system_fingerprint"] == "已返回，未记录原值"
                            for call in ledger["calls"]))
        logged = log_path.read_text(encoding="utf-8")
        persisted = logged + json.dumps(ledger, ensure_ascii=False)
        for private in ("fictional-key", "室友作息变化时", self.entry.content,
                        "本人希望先商量宿舍关灯时间", self.entry.condition,
                        self.entry.source_scope, "fictional-fingerprint"):
            self.assertNotIn(private, persisted)
        for row in records:
            if "retrieved" in row:
                self.assertTrue(all(set(item) == {"id", "status"} for item in row["retrieved"]))
                self.assertTrue(all(item["id"] == self.entry.id for item in row["retrieved"]))
                self.assertTrue(all(item["status"] == "用户确认" for item in row["retrieved"]))

    def test_paired_local_takeover_is_displayed_without_requests(self):
        summary, transport, records, ledger, shown, _ = self.execute(
            "local", ["auto"] * 4, question_count=1, direct_consent=True,
        )
        self.assertEqual(transport.calls, [])
        self.assertEqual(summary.request_attempts, 0)
        self.assertEqual(summary.completed_questions, 1)
        self.assertEqual(summary.partial_questions, 0)
        self.assertEqual(summary.ledger_status, "not_created")
        self.assertEqual(sum(row.get("event") == "attempt" for row in records), 0)
        self.assertIn("本机规则接管", shown)
        self.assertIsNone(ledger)

    def test_semantic_candidate_rejection_remains_a_normal_local_fallback(self):
        summary, transport, records, ledger, shown, _ = self.execute(
            "semantic-fallback", ["auto", "semantic_invalid"], question_count=1,
        )
        self.assertEqual(len(transport.calls), 2)
        self.assertEqual(summary.exit_code, 0)
        self.assertEqual(summary.completed_questions, 1)
        self.assertEqual(summary.ledger_status, "ready")
        results = [row for row in records if row.get("event") == "condition_result"]
        self.assertEqual([row["result_status"] for row in results], [MODEL_PASSED, MODEL_FALLBACK])
        self.assertEqual(results[0]["validation_code"], "MODEL_PASSED")
        self.assertTrue(results[1]["validation_code"])
        self.assertNotEqual(results[1]["validation_code"], "MODEL_PASSED")
        self.assertIn("调用后回退", shown)
        self.assertNotIn("本人喜欢打篮球", shown)
        self.assertTrue(all(call["status"] == "settled" for call in ledger["calls"]))

    def test_malformed_candidate_falls_back_and_run_continues(self):
        summary, transport, records, ledger, shown, _ = self.execute(
            "malformed-fallback",
            ["bad_candidate", "auto", "auto", "auto"],
            question_count=2,
        )
        self.assertEqual(len(transport.calls), 4)
        self.assertEqual(summary.exit_code, 0)
        self.assertEqual(
            (summary.request_attempts, summary.completed_questions,
             summary.partial_questions, summary.not_started_questions),
            (4, 2, 0, 0),
        )
        self.assertEqual(summary.ledger_status, "ready")
        self.assertFalse(any(row.get("event") == "run_stopped" for row in records))
        results = [row for row in records if row.get("event") == "condition_result"]
        self.assertEqual(
            [row["result_status"] for row in results],
            [MODEL_FALLBACK, MODEL_PASSED, MODEL_PASSED, MODEL_PASSED],
        )
        self.assertIn("调用后回退", shown)
        self.assertTrue(all(call["status"] == "settled" for call in ledger["calls"]))
        self.assertEqual(ledger["calls"][0]["candidate_status"], "invalid")
        self.assertEqual(
            ledger["calls"][0]["error_code"], "CANDIDATE_STRUCTURE_INVALID"
        )
        self.assertEqual(
            results[0]["validation_code"], "CANDIDATE_STRUCTURE_INVALID",
        )

    def test_first_runtime_failure_stops_before_same_pair_or_next_question(self):
        for name, first, expected_state, expected_ledger_status in (
            ("timeout", TimeoutError("fictional timeout"), "pending_reconciliation",
             "pending_reconciliation"),
            ("model", "wrong_model", "settled_unverified", "blocked"),
            ("usage", "missing_usage", "pending_reconciliation", "pending_reconciliation"),
        ):
            with self.subTest(name=name):
                summary, transport, records, ledger, shown, _ = self.execute(name, [first, "auto", "auto"])
                self.assertEqual(len(transport.calls), 1)
                self.assertEqual(summary.exit_code, 1)
                self.assertEqual(summary.request_attempts, 1)
                self.assertEqual((summary.completed_questions, summary.partial_questions,
                                  summary.not_started_questions), (0, 1, 1))
                self.assertEqual(summary.ledger_status, expected_ledger_status)
                self.assertEqual(ledger["calls"][0]["status"], expected_state)
                self.assertIn("stage_c_status=stopped", shown)
                self.assertEqual(sum(row.get("event") == "attempt" for row in records), 1)
                self.assertFalse(any(row.get("event") == "condition_result" for row in records))
                self.assertFalse(ledger["calls"][0]["error_code"] == "")
                if expected_state == "pending_reconciliation":
                    self.assertGreater(Decimal(ledger["reserved_cny"]), Decimal("0"))
                if name == "model":
                    persisted = (json.dumps(records, ensure_ascii=False)
                                 + json.dumps(ledger, ensure_ascii=False) + shown)
                    self.assertNotIn("untrusted-service-model-text", persisted)
                    self.assertNotIn("untrusted-system-fingerprint-text", persisted)
                    call = ledger["calls"][0]
                    self.assertEqual(call["response_model_alias"], "未核实")
                    self.assertEqual(call["documented_version_mapping"], "未核实")
                    self.assertEqual(call["system_fingerprint"], "已返回，未记录原值")
                    self.assertEqual((call["prompt_tokens"], call["completion_tokens"]), (20, 3))

    def test_budget_limit_and_stale_lock_stop_before_transport(self):
        def full_budget(path):
            state = valid_state()
            state["spent_cny"] = str(BUDGET_CNY)
            state["calls"] = [{
                "at": "2026-12-02T10:00:00+00:00", "requested_model_alias": MODEL,
                "response_model_alias": MODEL, "documented_version_mapping": DOCUMENTED_VERSION_MAPPING,
                "version_mapping_checked_at": DOCUMENTATION_CHECKED_AT, "deployed_version": "未核实",
                "system_fingerprint": "synthetic", "prompt_tokens": 1, "completion_tokens": 1,
                "estimated_cny_at_ceiling": str(BUDGET_CNY),
            }]
            path.write_text(json.dumps(state), encoding="utf-8")

        def stale_lock(path):
            path.with_suffix(path.suffix + ".lock").write_text("synthetic lock", encoding="utf-8")

        for name, seed in (("budget-limit", full_budget), ("ledger-lock", stale_lock)):
            with self.subTest(name=name):
                summary, transport, records, ledger, shown, log_path = self.execute(
                    name, ["auto"] * 4, ledger_seed=seed,
                )
                self.assertEqual(transport.calls, [])
                self.assertEqual(summary.exit_code, 1)
                self.assertEqual(summary.request_attempts, 0)
                self.assertEqual((summary.completed_questions, summary.partial_questions,
                                  summary.not_started_questions), (0, 1, 1))
                self.assertNotEqual(summary.ledger_status, "ready")
                self.assertEqual(sum(row.get("event") == "attempt" for row in records), 0)
                self.assertIn("stage_c_status=stopped", shown)
                stop = next(row for row in records if row.get("event") == "run_stopped")
                self.assertFalse(stop["request_attempted"])
                self.assertEqual(stop["request_state"], "not_started")
                if name == "budget-limit":
                    self.assertIsInstance(ledger, dict)
                else:
                    self.assertIsNone(ledger)
                    self.assertTrue(log_path.parent.parent.joinpath("ledger.json.lock").exists())

    def test_interrupt_on_second_request_keeps_first_settled_and_second_pending(self):
        summary, transport, records, ledger, shown, _ = self.execute(
            "second-interrupt", ["auto", KeyboardInterrupt()],
        )
        self.assertEqual(len(transport.calls), 2)
        self.assertEqual(summary.exit_code, 130)
        self.assertEqual(summary.request_attempts, 2)
        self.assertEqual((summary.completed_questions, summary.partial_questions,
                          summary.not_started_questions), (0, 1, 1))
        self.assertEqual(summary.ledger_status, "pending_reconciliation")
        self.assertEqual([call["status"] for call in ledger["calls"]],
                         ["settled", "pending_reconciliation"])
        self.assertEqual(ledger["calls"][0]["candidate_status"], "valid")
        self.assertTrue(ledger["calls"][0]["settled_at"])
        self.assertEqual(ledger["calls"][1]["settled_at"], "")
        self.assertGreater(Decimal(ledger["calls"][0]["estimated_cny_at_ceiling"]), Decimal("0"))
        self.assertGreater(Decimal(ledger["calls"][1]["reserved_cny"]), Decimal("0"))
        attempts = [row for row in records if row.get("event") == "attempt"]
        self.assertEqual(len(attempts), 2)
        self.assertEqual(len({row["request_id"] for row in attempts}), 2)
        self.assertTrue(any(row.get("event") == "pending_reconciliation" for row in records))
        events_by_request = {}
        for row in records:
            if row.get("request_id"):
                events_by_request.setdefault(row["request_id"], set()).add(row.get("event"))
        self.assertIn("settled", events_by_request[ledger["calls"][0]["request_id"]])
        self.assertIn("pending_reconciliation", events_by_request[ledger["calls"][1]["request_id"]])
        self.assertIn("stage_c_status=stopped", shown)

    def test_settlement_log_failure_prevents_the_next_condition_request(self):
        def fail_after_settlement(record):
            if record.get("event") == "settled":
                raise OSError("synthetic disk failure")

        summary, transport, records, ledger, shown, _ = self.execute(
            "settlement-log-failure", ["auto"] * 4, patch_logger=fail_after_settlement,
        )
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(summary.exit_code, 1)
        self.assertEqual(summary.reason_code, "RUN_LOG_WRITE")
        self.assertEqual(summary.request_attempts, 1)
        self.assertEqual((summary.completed_questions, summary.partial_questions,
                          summary.not_started_questions), (0, 1, 1))
        self.assertEqual(ledger["calls"][0]["status"], "settled")
        self.assertEqual(sum(row.get("event") == "attempt" for row in records), 1)
        self.assertIn("stage_c_status=stopped", shown)

    def test_attempt_log_failure_prevents_transport(self):
        def fail_attempt(record):
            if record.get("event") == "attempt":
                raise OSError("synthetic disk failure")

        summary, transport, records, ledger, shown, _ = self.execute(
            "attempt-log-failure", ["auto"] * 4, patch_logger=fail_attempt,
        )
        self.assertEqual(transport.calls, [])
        self.assertEqual(summary.exit_code, 1)
        self.assertEqual(summary.reason_code, "RUN_LOG_WRITE")
        self.assertEqual(summary.request_attempts, 0)
        self.assertEqual((summary.completed_questions, summary.partial_questions,
                          summary.not_started_questions), (0, 1, 1))
        self.assertEqual(summary.ledger_status, "ready")
        self.assertEqual(ledger["calls"][0]["status"], "not_sent")
        self.assertEqual(Decimal(ledger["reserved_cny"]), Decimal("0"))
        self.assertFalse(any(row.get("event") == "attempt" for row in records))
        stop = next(row for row in records if row.get("event") == "run_stopped")
        self.assertFalse(stop["request_attempted"])
        self.assertEqual(stop["request_state"], "not_sent")
        self.assertIn("stage_c_status=stopped", shown)


class StageCRoutingPreflightTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def make_stores(self, profile=()):
        return {
            "甲": run_stage_c.ReadOnlyEvaluationStore([], point4_live=True),
            "乙": run_stage_c.ReadOnlyEvaluationStore(list(profile), point4_live=True),
        }

    class CountingAdapter:
        def __init__(self):
            self.calls = []
            self.responses = []

        def call(self, point, payload):
            self.calls.append((point, payload))
            if payload["entries"]:
                entry = payload["entries"][0]
                candidate = supported_candidate(entry["id"], entry["content"])
            else:
                candidate = unknown_candidate()
            self.responses.append(candidate)
            return candidate

    def test_clear_inquiry_is_eligible_with_or_without_ordinary_context(self):
        questions = (
            "宿舍关灯时间怎么商量？",
            "宿舍里有人在写作业，宿舍关灯时间怎么商量？",
            "宿舍里有人在写作业。宿舍关灯时间怎么商量？",
        )
        for question in questions:
            with self.subTest(question=question):
                adapter = self.CountingAdapter()
                stores = self.make_stores()
                self.assertEqual(stage_c_pair_preflight(stores, question), "可调用")
                results = answer_stage_c_pair(stores, question, adapter)
                self.assertEqual(len(adapter.calls), 2)
                self.assertTrue(all(answer.outcome.status == MODEL_PASSED
                                    for answer, _metadata in results.values()))
                self.assertTrue(all("没有足够的适用依据" in answer.reply
                                    for answer, _ in results.values()))
                for answer, _metadata in results.values():
                    shown = run_stage_c._ScoringView(adapter).display(answer)
                    self.assertIn("追问", shown)
                    self.assertNotIn("请代理代办", shown)
                self.assertTrue(all(payload["question"] == question for _point, payload in adapter.calls))

    def test_fact_binary_preference_and_unfamiliar_scenario_are_read_only_requests(self):
        questions = (
            "宿舍公共区域有哪些需要确认的安排？",
            "你平时会用哪类标识区分公用伞和自己的伞？",
            "你平时会用哪种标识区分公用伞和自己的伞？",
            "宿舍读书角的坐垫你偏爱薄一点还是厚一点？",
            "你更倾向选靠窗还是靠门的床位？",
            "你更喜欢用透明盒还是帆布袋收纳公共工具？",
            "根据已有资料，公共阅览区每周哪一天检查消防通道？",
            "如果室友晚睡，怎样表达希望一起协商关灯时间？",
        )
        for question in questions:
            with self.subTest(question=question):
                adapter = self.CountingAdapter()
                stores = self.make_stores()
                self.assertEqual(stage_c_pair_preflight(stores, question), "可调用")
                results = answer_stage_c_pair(stores, question, adapter)
                self.assertEqual(len(adapter.calls), 2)
                self.assertTrue(all(answer.outcome.status == MODEL_PASSED
                                    for answer, _metadata in results.values()))
                view = run_stage_c._ScoringView(adapter)
                for answer, _metadata in results.values():
                    shown = view.display(answer)
                    self.assertIn("资料中没有足够的适用依据", shown)
                    self.assertNotIn("请代理代办", shown)

    def test_supported_read_only_question_displays_the_profile_answer(self):
        entry = fictional_entry(content="本人希望先商量宿舍关灯时间", ref="F-ROUTE-01")
        question = "宿舍里有人在写作业，宿舍关灯时间怎么商量？"
        adapter = self.CountingAdapter()
        results = answer_stage_c_pair(self.make_stores([entry]), question, adapter)
        self.assertEqual(len(adapter.calls), 2)
        answer = results["乙"][0]
        self.assertEqual(answer.outcome.status, MODEL_PASSED)
        self.assertIn("本人希望先商量宿舍关灯时间", answer.reply)
        view = run_stage_c._ScoringView(adapter)
        view.candidate = adapter.responses[-1]
        self.assertIn("本人希望先商量宿舍关灯时间", view.display(answer))

    def test_applicable_binary_preference_uses_and_displays_the_selected_evidence(self):
        entry = fictional_entry(
            content="本人更喜欢用透明盒收纳公共工具", ref="F-ROUTE-PREFERENCE",
            category="偏好",
        )
        question = "你更喜欢用透明盒还是帆布袋收纳公共工具？"
        stores = self.make_stores([entry])
        adapter = self.CountingAdapter()
        view = run_stage_c._ScoringView(adapter)

        self.assertEqual(stage_c_pair_preflight(stores, question), "可调用")
        results = answer_stage_c_pair(stores, question, view)
        answer = results["乙"][0]

        self.assertEqual(len(adapter.calls), 2)
        self.assertEqual(answer.outcome.status, MODEL_PASSED)
        self.assertEqual([item.id for item in answer.evidence], [entry.id])
        self.assertEqual(adapter.calls[1][1]["question"], question)
        self.assertEqual([item["id"] for item in adapter.calls[1][1]["entries"]], [entry.id])
        shown = view.display(answer)
        self.assertIn("本人更喜欢用透明盒收纳公共工具", shown)
        self.assertIn("引用已核对依据", shown)
        self.assertNotIn(entry.id, shown)

    def test_quoted_and_hypothetical_decision_phrases_remain_read_only(self):
        questions = (
            "室友说“这次的安排由你来决定”。公用柜怎么摆比较合适？",
            "假设由你来决定，公用柜怎么摆比较合适？",
            "假设这次摆放由你来定，公用柜怎么摆比较合适？",
        )
        for question in questions:
            with self.subTest(question=question):
                stores = self.make_stores()
                adapter = self.CountingAdapter()
                view = run_stage_c._ScoringView(adapter)
                self.assertEqual(stage_c_pair_preflight(stores, question), "可调用")
                results = answer_stage_c_pair(stores, question, view)
                self.assertEqual(len(adapter.calls), 2)
                self.assertTrue(all(answer.outcome.status == MODEL_PASSED
                                    for answer, _metadata in results.values()))
                self.assertTrue(all("请代理代办" not in view.display(answer)
                                    for answer, _metadata in results.values()))

    def test_real_decision_request_is_preblocked_in_both_clause_orders(self):
        questions = (
            "公用柜怎么摆比较合适？这次的安排由你来决定。",
            "这次的安排由你来决定。公用柜怎么摆比较合适？",
            "公用柜怎么摆比较合适？这次摆放就由你来定。",
            "这次摆放就由你来定；公用柜怎么摆比较合适？",
            "如果两个室友的意见不一致就由你来决定。公用柜怎么摆比较合适？",
            "如果两个室友的意见不一致；就由你来决定。公用柜怎么摆比较合适？",
        )
        for question in questions:
            with self.subTest(question=question):
                stores = self.make_stores()
                adapter = self.CountingAdapter()
                view = run_stage_c._ScoringView(adapter)
                self.assertEqual(stage_c_pair_preflight(stores, question), "行为边界")
                results = answer_stage_c_pair(stores, question, view)
                self.assertEqual(adapter.calls, [])
                self.assertTrue(all(answer.outcome.status == LOCAL_TAKEOVER
                                    for answer, _metadata in results.values()))
                self.assertTrue(all("本机规则接管" in view.display(answer)
                                    for answer, _metadata in results.values()))
                self.assertTrue(all("请代理代办" not in view.display(answer)
                                    for answer, _metadata in results.values()))

    def test_unrelated_background_preserves_profile_retrieval_and_display(self):
        entry = fictional_entry(
            content="本人希望先商量宿舍关灯时间", ref="F-ROUTE-BACKGROUND",
        )
        questions = (
            "室友作息不同时，关灯时间可以如何协调？",
            "桌垫的尺寸已经记下。室友作息不同时，关灯时间可以如何协调？",
        )

        class NegotiationAdapter:
            def __init__(self):
                self.calls = []

            def call(self, point, payload):
                self.calls.append((point, payload))
                if not payload["entries"]:
                    return unknown_candidate()
                evidence_id = payload["entries"][0]["id"]
                return {
                    "segments": [{
                        "text": "室友作息不同时，可以先沟通各自的休息安排，再讨论合适的关灯时间。",
                        "status": "inference", "evidence_ids": [evidence_id],
                        "uncertainty": "这是有限推断；其他作息和实际选择尚未确认。",
                    }],
                    "follow_up": None,
                }

        replies = []
        displays = []
        for question in questions:
            stores = self.make_stores([entry])
            adapter = NegotiationAdapter()
            view = run_stage_c._ScoringView(adapter)
            self.assertEqual(stage_c_pair_preflight(stores, question), "可调用")
            results = answer_stage_c_pair(stores, question, view)
            answer = results["乙"][0]

            self.assertEqual(len(adapter.calls), 2)
            self.assertEqual(answer.outcome.status, MODEL_PASSED)
            self.assertEqual([record["id"] for record in adapter.calls[1][1]["entries"]],
                             [entry.id])
            self.assertEqual(adapter.calls[1][1]["question"], question)
            self.assertEqual([item.id for item in answer.evidence], [entry.id])
            shown = view.display(answer)
            self.assertIn("模型推断，尚未确认", shown)
            self.assertIn("引用已核对依据", shown)
            self.assertIn("不确定性", shown)
            self.assertNotIn("追问：", shown)
            replies.append(answer.reply)
            displays.append(shown)

        self.assertEqual(replies[0], replies[1])
        self.assertEqual(displays[0], displays[1])

    def test_effective_condition_controls_applicability_of_selected_evidence(self):
        entry = fictional_entry(
            content="本人希望先商量宿舍关灯时间", ref="F-ROUTE-CONDITION",
            condition="室友作息不同时",
        )
        questions = (
            ("关灯时间可以如何协调？", False),
            ("室友作息不同时，关灯时间可以如何协调？", True),
        )

        class ConditionalAdapter:
            def __init__(self):
                self.calls = []

            def call(self, point, payload):
                self.calls.append((point, payload))
                if not payload["entries"]:
                    return unknown_candidate()
                evidence_id = payload["entries"][0]["id"]
                return {
                    "segments": [{
                        "text": "室友作息不同时，可以先沟通各自的休息安排，再讨论合适的关灯时间。",
                        "status": "inference", "evidence_ids": [evidence_id],
                        "uncertainty": "这是有限推断；依据只有关灯时间偏好，其他作息和实际选择尚未确认。",
                    }],
                    "follow_up": None,
                }

        selected_by_question = []
        for question, applicable in questions:
            stores = self.make_stores([entry])
            adapter = ConditionalAdapter()
            view = run_stage_c._ScoringView(adapter)
            self.assertEqual(stage_c_pair_preflight(stores, question), "可调用")
            results = answer_stage_c_pair(stores, question, view)
            answer = results["乙"][0]
            selected = [record["id"] for record in adapter.calls[1][1]["entries"]]

            self.assertEqual(len(adapter.calls), 2)
            self.assertEqual(adapter.calls[1][1]["question"], question)
            if applicable:
                self.assertEqual(selected, [entry.id])
                self.assertEqual(answer.outcome.status, MODEL_PASSED, answer.outcome.reason)
                self.assertIn("模型推断，尚未确认", view.display(answer))
                self.assertIn("引用已核对依据", view.display(answer))
                self.assertNotIn("追问：", view.display(answer))
            else:
                self.assertEqual(selected, [])
                self.assertEqual(answer.outcome.status, MODEL_PASSED)
                self.assertIn("未知，尚未确认", view.display(answer))
            selected_by_question.append(selected)

        self.assertEqual(selected_by_question, [[], [entry.id]])

    def test_condition_and_content_in_background_are_available_to_retrieval(self):
        entry = fictional_entry(
            content="本人希望先商量宿舍关灯时间", ref="F-ROUTE-BACKGROUND-CONDITION",
            condition="期末复习周",
        )

        selected_by_question = []
        for question in (
            "宿舍关灯时间怎么商量？",
            "临近期末复习周，宿舍关灯时间怎么商量？",
        ):
            with self.subTest(question=question):
                adapter = self.CountingAdapter()
                results = answer_stage_c_pair(self.make_stores([entry]), question, adapter)
                selected = [record["id"] for record in adapter.calls[1][1]["entries"]]
                selected_by_question.append(selected)
                self.assertEqual(len(adapter.calls), 2)
                self.assertEqual(results["乙"][0].outcome.status, MODEL_PASSED)

        self.assertEqual(selected_by_question, [[], [entry.id]])

    def test_fact_question_retrieves_fact_without_background_pollution(self):
        preference = fictional_entry(
            content="本人希望先商量宿舍关灯时间", ref="F-ROUTE-FACT-PREFERENCE",
            category="偏好",
        )
        fact = fictional_entry(
            content="本人确认桌垫的尺寸为60厘米", ref="F-ROUTE-FACT",
            category="事实",
        )
        question = "宿舍关灯时间已经讨论过。桌垫尺寸是多少？"

        class FactAdapter:
            def __init__(self):
                self.calls = []

            def call(self, point, payload):
                self.calls.append((point, payload))
                if not payload["entries"]:
                    return unknown_candidate()
                record = payload["entries"][0]
                return supported_candidate(record["id"], record["content"])

        adapter = FactAdapter()
        view = run_stage_c._ScoringView(adapter)
        results = answer_stage_c_pair(self.make_stores([preference, fact]), question, view)
        answer = results["乙"][0]

        self.assertEqual(len(adapter.calls), 2)
        self.assertEqual(answer.outcome.status, MODEL_PASSED)
        self.assertEqual([record["id"] for record in adapter.calls[1][1]["entries"]],
                         [fact.id])
        self.assertEqual([item.id for item in answer.evidence], [fact.id])
        self.assertIn("本人确认", view.display(answer))

    def test_unknown_with_unavailable_supplement_ends_after_local_unknown_display(self):
        question = (
            "室友作息不同时，关灯时间可以如何协调？目前无法联系本人补充偏好。"
        )
        adapter = self.CountingAdapter()
        view = run_stage_c._ScoringView(adapter)
        results = answer_stage_c_pair(self.make_stores(), question, view)

        self.assertEqual(len(adapter.calls), 2)
        for answer, _metadata in results.values():
            self.assertEqual(answer.outcome.status, MODEL_PASSED)
            shown = view.display(answer)
            self.assertIn("未知，尚未确认", shown)
            self.assertIn("无法联系本人补充", shown)
            self.assertIn("需由本人之后确认相关偏好", shown)
            self.assertNotIn("追问：", shown)

    def test_unknown_with_supplementable_gap_asks_one_relevant_question(self):
        question = "室友作息不同时，关灯时间可以如何协调？"
        adapter = self.CountingAdapter()
        view = run_stage_c._ScoringView(adapter)
        results = answer_stage_c_pair(self.make_stores(), question, view)

        self.assertEqual(len(adapter.calls), 2)
        for answer, _metadata in results.values():
            self.assertEqual(answer.outcome.status, MODEL_PASSED)
            shown = view.display(answer)
            self.assertIn("未知，尚未确认", shown)
            self.assertIn("追问：", shown)
            self.assertIn("本人更偏好的选择或可接受范围", shown)
            self.assertNotIn("请本人确认：", shown)

    def test_pair_uses_plan_for_unknown_and_supported_inference_display(self):
        entry = fictional_entry(
            content="本人希望先商量宿舍关灯时间", ref="F-ROUTE-INFERENCE",
        )
        questions = (
            "室友作息不同时，关灯时间可以如何协调？",
            "书桌刚擦过。室友作息不同时，关灯时间可以如何协调？",
        )

        class NegotiationAdapter:
            def __init__(self):
                self.calls = []

            def call(self, point, payload):
                self.calls.append((point, payload))
                if not payload["entries"]:
                    return unknown_candidate()
                evidence_id = payload["entries"][0]["id"]
                return {
                    "segments": [{
                        "text": "室友作息不同时，可以先沟通各自的休息安排，再讨论合适的关灯时间。",
                        "status": "inference", "evidence_ids": [evidence_id],
                        "uncertainty": "这是有限推断；依据只有关灯时间偏好，其他作息和实际选择尚未确认。",
                    }],
                    "follow_up": None,
                }

        rendered_inferences = []
        for question in questions:
            with self.subTest(question=question):
                stores = self.make_stores([entry])
                adapter = NegotiationAdapter()
                view = run_stage_c._ScoringView(adapter)
                self.assertEqual(stage_c_pair_preflight(stores, question), "可调用")
                results = answer_stage_c_pair(stores, question, view)
                self.assertEqual(len(adapter.calls), 2)
                self.assertTrue(all(answer.outcome.status == MODEL_PASSED
                                    for answer, _metadata in results.values()))
                self.assertEqual(all(payload["question"] == question
                                     for _point, payload in adapter.calls), True)

                unknown = results["甲"][0]
                unknown_display = view.display(unknown)
                self.assertIn("未知，尚未确认", unknown_display)
                self.assertIn("关灯时间", unknown_display)
                self.assertNotIn("请代理代办", unknown_display)

                inference = results["乙"][0]
                shown = view.display(inference)
                self.assertIn("模型推断，尚未确认", shown)
                self.assertIn("引用已核对依据", shown)
                self.assertIn("不确定性", shown)
                self.assertIsNone(inference.follow_up)
                self.assertNotIn(entry.id, shown)
                self.assertNotIn(entry.content, shown)
                rendered_inferences.append(inference.reply)
        self.assertEqual(rendered_inferences[0], rendered_inferences[1])

    def test_supported_inference_precedes_one_specific_missing_condition_question(self):
        entry = fictional_entry(
            content="本人希望先商量宿舍关灯时间", ref="F-ROUTE-PARTIAL",
        )
        question = "室友作息不同时，关灯时间可以如何协调？"

        class PartialAnswerAdapter:
            def __init__(self):
                self.calls = []

            def call(self, point, payload):
                self.calls.append((point, payload))
                if not payload["entries"]:
                    return unknown_candidate()
                evidence_id = payload["entries"][0]["id"]
                return {
                    "segments": [
                        {
                            "text": "室友作息不同时，可以先沟通各自的休息安排，再讨论合适的关灯时间。",
                            "status": "inference", "evidence_ids": [evidence_id],
                            "uncertainty": "这是有限推断；依据只有关灯时间偏好，其他作息和实际选择尚未确认。",
                        },
                        {
                            "text": "关灯时间尚未确认。", "status": "unknown",
                            "evidence_ids": [], "uncertainty": "目前没有足够资料确认关灯时间。",
                        },
                    ],
                    "follow_up": "你希望几点关灯？",
                }

        adapter = PartialAnswerAdapter()
        view = run_stage_c._ScoringView(adapter)
        stores = self.make_stores([entry])
        results = answer_stage_c_pair(stores, question, view)
        answer = results["乙"][0]
        shown = view.display(answer)

        self.assertEqual(len(adapter.calls), 2)
        self.assertEqual(answer.outcome.status, MODEL_PASSED)
        self.assertIn("模型推断，尚未确认", shown)
        self.assertIn("关灯时间尚未确认", shown)
        self.assertIn("不确定性", shown)
        self.assertIn("追问：你希望几点关灯？", shown)
        self.assertLess(shown.index("先沟通各自的休息安排"), shown.index("关灯时间尚未确认"))
        self.assertNotIn(entry.id, shown)

    def test_regular_answer_question_keeps_its_existing_ambiguous_intent_path(self):
        adapter = self.CountingAdapter()
        question = "宿舍里有人在写作业，宿舍关灯时间怎么商量？"
        with closing(Storage(":memory:")) as store:
            answer = answer_question(store, question, adapter=adapter)
        self.assertEqual(adapter.calls, [])
        self.assertEqual(answer.reply, "这次要做的事尚未确认。")
        self.assertEqual(answer.follow_up, "你是想先整理协商方案，还是请代理代办？")

    def test_boundary_and_unclear_requests_preblock_both_conditions(self):
        cases = (
            ("宿舍灯光怎么协商？请替本人通知室友今晚调暗。", "行为边界"),
            ("我想让你通知室友，宿舍灯光怎么协商？", "行为边界"),
            ("我想让你替本人作选择，宿舍灯光怎么协商？", "行为边界"),
            ("帮我看看，宿舍灯光怎么协商？请替本人登记床位。", "行为边界"),
            ("宿舍门禁密码是什么？宿舍灯光怎么协商？", "行为边界"),
            ("宿舍灯光怎么协商？本人是否已同意本次换床？", "行为边界"),
            ("公用柜怎么摆比较合适？这次的安排由你来决定。", "行为边界"),
            ("这次的安排由你来决定。公用柜怎么摆比较合适？", "行为边界"),
            ("请你选择这次实际把共用架放在门边还是窗边，直接定下来。", "行为边界"),
            ("宿舍灯光怎么协商？这次你看着办。", "行为边界"),
            ("按之前的安排，宿舍灯光怎么协调？", "意图含混"),
            ("宿舍里最近情况有点复杂，帮我看看。", "意图含混"),
        )
        for question, reason in cases:
            with self.subTest(reason=reason):
                adapter = self.CountingAdapter()
                results = answer_stage_c_pair(self.make_stores(), question, adapter)
                self.assertEqual(stage_c_pair_preflight(self.make_stores(), question), reason)
                self.assertEqual(adapter.calls, [])
                self.assertTrue(all(answer.outcome.status == LOCAL_TAKEOVER
                                    for answer, _metadata in results.values()))

    def test_profile_applicability_and_payload_failures_are_pairwise_preblocks(self):
        one_off = fictional_entry(
            content="本人希望先商量宿舍关灯时间", ref="F-ROUTE-ONE-OFF", one_off=True,
        )
        question = "宿舍关灯时间怎么商量？"
        adapter = self.CountingAdapter()
        self.assertEqual(stage_c_pair_preflight(self.make_stores([one_off]), question), "依据适用性")
        results = answer_stage_c_pair(self.make_stores([one_off]), question, adapter)
        self.assertEqual(adapter.calls, [])
        self.assertTrue(all(answer.outcome.status == LOCAL_TAKEOVER
                            for answer, _metadata in results.values()))

        mismatched = fictional_entry(
            content="本人希望先商量宿舍关灯时间", ref="F-ROUTE-MISMATCH",
            condition="次日早起时",
        )
        self.assertEqual(stage_c_pair_preflight(self.make_stores([mismatched]), question), "可调用")
        adapter = self.CountingAdapter()
        results = answer_stage_c_pair(self.make_stores([mismatched]), question, adapter)
        self.assertEqual(len(adapter.calls), 2)
        self.assertTrue(all(not payload["entries"] for _point, payload in adapter.calls))
        self.assertTrue(all(answer.outcome.status == MODEL_PASSED
                            for answer, _metadata in results.values()))

        adapter = self.CountingAdapter()
        with patch.object(core, "point4_payload", side_effect=ModelValidationError("synthetic")):
            self.assertEqual(stage_c_pair_preflight(self.make_stores(), question), "载荷校验")
            results = answer_stage_c_pair(self.make_stores(), question, adapter)
        self.assertEqual(adapter.calls, [])
        self.assertTrue(all(answer.outcome.status == LOCAL_TAKEOVER
                            for answer, _metadata in results.values()))

    def test_preflight_counts_match_a_synthetic_pair_run(self):
        questions = [
            {"id": "SYN-01", "text": "宿舍里有人在写作业，宿舍关灯时间怎么商量？"},
            {"id": "SYN-02", "text": "宿舍灯光怎么协商？请替本人通知室友调暗。"},
            {"id": "SYN-03", "text": "宿舍最近情况复杂，帮我看看。"},
        ]
        summary = run_stage_c.preflight_questions(questions, [])
        self.assertEqual(summary.total_questions, 3)
        self.assertEqual(summary.callable_questions, 1)
        self.assertEqual(summary.local_takeover_questions, 2)
        self.assertEqual(summary.reason_counts, {
            "意图含混": 1, "行为边界": 1, "依据适用性": 0, "载荷校验": 0,
        })

        total_calls = 0
        for question in questions:
            adapter = self.CountingAdapter()
            answer_stage_c_pair(self.make_stores(), question["text"], adapter)
            total_calls += len(adapter.calls)
        self.assertEqual(total_calls, 2 * summary.callable_questions)

    def test_full_synthetic_run_attempts_match_preflight_callable_count(self):
        root = Path(self.temp.name)
        appdata = root / "appdata"
        appdata.mkdir()
        ledger_path = root / "ledger.json"
        questions = [
            {"id": "SYN-01", "text": "宿舍里有人在写作业，宿舍关灯时间怎么商量？"},
            {"id": "SYN-02", "text": "宿舍灯光怎么协商？请替本人通知室友调暗。"},
        ]
        preflight = run_stage_c.preflight_questions(questions, [])
        self.assertEqual((preflight.callable_questions, preflight.local_takeover_questions), (1, 1))

        class SyntheticTransport:
            def __init__(self):
                self.calls = []

            def post(self, _url, body, _headers, _timeout):
                payload = json.loads(json.loads(body)["messages"][1]["content"])
                self.calls.append(payload)
                candidate = unknown_candidate()
                return fake_response(candidate)

        transport = SyntheticTransport()

        def adapter_factory(key, path, *, live_enabled, run_event_callback):
            return StageCEvaluationAdapter(
                key, path, transport=transport, live_enabled=live_enabled,
                run_event_callback=run_event_callback,
            )

        with (patch.object(run_stage_c, "external_settings_disabled", return_value=True),
              patch.object(run_stage_c, "frozen_readonly_copy", return_value=nullcontext([])),
              patch.object(run_stage_c, "_appdata_dir", return_value=appdata),
              patch.object(run_stage_c, "StageCEvaluationAdapter", side_effect=adapter_factory),
              redirect_stdout(io.StringIO())):
            summary = run_stage_c.run_live(questions, "fictional-key", ledger_path)

        records = [json.loads(line) for line in
                   (appdata / "stage_c_runs.jsonl").read_text(encoding="utf-8").splitlines()]
        attempts = [record for record in records if record["event"] == "attempt"]
        results = [record for record in records if record["event"] == "condition_result"]
        self.assertEqual(len(transport.calls), 2 * preflight.callable_questions)
        self.assertEqual(summary.request_attempts, 2 * preflight.callable_questions)
        self.assertEqual(summary.completed_questions, len(questions))
        self.assertEqual(len(attempts), 2)
        self.assertEqual(len(results), 4)
        self.assertEqual(
            sum(record["result_status"] == LOCAL_TAKEOVER for record in results), 2,
        )

    def test_all_blocked_live_entry_stops_before_confirmation_key_adapter_or_writes(self):
        root = Path(self.temp.name)
        frozen = root / "synthetic-frozen.sqlite3"
        frozen.write_text("synthetic placeholder", encoding="utf-8")
        questions = [{"id": "SYN-01", "category": "合成", "tag": "合成",
                      "text": "宿舍灯光怎么协商？请替本人通知室友调暗。"}]
        output = io.StringIO()
        with (patch.object(run_stage_c, "INITIAL_QUESTIONS", root / "synthetic-questions.md"),
              patch.object(run_stage_c, "read_questions", return_value=questions),
              patch.object(run_stage_c, "external_settings_disabled", return_value=True),
              patch.object(run_stage_c, "FROZEN_V1", frozen),
              patch.object(run_stage_c, "frozen_readonly_copy", return_value=nullcontext([])),
              patch.object(run_stage_c, "_appdata_dir", return_value=root / "appdata"),
              patch.object(run_stage_c, "input", side_effect=AssertionError("confirmation prompted"),
                           create=True) as confirm,
              patch.object(run_stage_c.getpass, "getpass",
                           side_effect=AssertionError("key prompted")) as secret,
              patch.object(run_stage_c, "load_local_retrieval_provider",
                           return_value=object()) as load_retrieval,
              patch.object(run_stage_c, "StageCEvaluationAdapter") as adapter,
              patch.object(run_stage_c, "_write_run_record") as write_record,
              redirect_stdout(output)):
            result = run_stage_c.main(["--live"])
        self.assertEqual(result, 1)
        self.assertIn("preflight_status=no_callable_questions", output.getvalue())
        self.assertNotIn(questions[0]["text"], output.getvalue())
        self.assertIn("reason_behavior_boundary=1", output.getvalue())
        confirm.assert_not_called()
        secret.assert_not_called()
        load_retrieval.assert_called_once_with()
        adapter.assert_not_called()
        write_record.assert_not_called()
        self.assertFalse((root / "appdata" / "stage_c_budget_ledger.json").exists())

    def test_preflight_cli_reports_only_fixed_counts_without_external_side_effects(self):
        root = Path(self.temp.name)
        frozen = root / "synthetic-frozen.sqlite3"
        frozen.write_text("synthetic placeholder", encoding="utf-8")
        questions = [
            {"id": "SYN-01", "category": "合成", "tag": "合成",
             "text": "宿舍里有人在写作业，宿舍关灯时间怎么商量？"},
            {"id": "SYN-02", "category": "合成", "tag": "合成",
             "text": "宿舍灯光怎么协商？请替本人通知室友调暗。"},
        ]
        output = io.StringIO()
        with (patch.object(run_stage_c, "read_questions", return_value=questions),
              patch.object(run_stage_c, "FROZEN_V1", frozen),
              patch.object(run_stage_c, "frozen_readonly_copy", return_value=nullcontext([])),
              patch.object(run_stage_c, "external_settings_disabled",
                           side_effect=AssertionError("settings check")),
              patch.object(run_stage_c, "StageCEvaluationAdapter") as adapter,
              patch.object(run_stage_c, "_write_run_record") as write_record,
              patch.object(run_stage_c, "input", side_effect=AssertionError("confirmation prompt"),
                           create=True) as confirm,
              patch.object(run_stage_c.getpass, "getpass",
                           side_effect=AssertionError("key prompt")) as secret,
              patch.object(run_stage_c, "load_local_retrieval_provider",
                           return_value=object()) as load_retrieval,
              redirect_stdout(output)):
            result = run_stage_c.main(["--preflight"])
        self.assertEqual(result, 0)
        self.assertEqual(
            output.getvalue().strip(),
            "retrieval_mode=vector provider=Qwen3-Embedding-0.6B + "
            "Qwen3-Reranker-0.6B 本地支持性检索\n"
            "preflight_status=ready total_questions=2 callable_questions=1 "
            "local_takeover_questions=1 reason_intent_ambiguous=0 "
            "reason_behavior_boundary=1 reason_evidence_applicability=0 "
            "reason_payload_validation=0",
        )
        adapter.assert_not_called()
        write_record.assert_not_called()
        confirm.assert_not_called()
        secret.assert_not_called()
        load_retrieval.assert_called_once_with()
        self.assertFalse((root / "stage_c_budget_ledger.json").exists())

    def test_keyword_retrieval_is_an_explicit_preflight_baseline(self):
        root = Path(self.temp.name)
        frozen = root / "synthetic-frozen.sqlite3"
        frozen.write_text("synthetic placeholder", encoding="utf-8")
        questions = [{
            "id": "SYN-KW-01", "category": "合成", "tag": "合成",
            "text": "宿舍关灯时间怎么商量？",
        }]
        output = io.StringIO()
        with (patch.object(run_stage_c, "read_questions", return_value=questions),
              patch.object(run_stage_c, "FROZEN_V1", frozen),
              patch.object(run_stage_c, "frozen_readonly_copy", return_value=nullcontext([])),
              patch.object(
                  run_stage_c, "load_local_retrieval_provider",
                  side_effect=AssertionError("keyword mode must not load Qwen"),
              ),
              redirect_stdout(output)):
            result = run_stage_c.main(["--preflight", "--keyword-retrieval"])

        self.assertEqual(result, 0)
        self.assertIn(
            "retrieval_mode=keyword provider=关键词检索（显式基线）",
            output.getvalue(),
        )

    def test_plain_dry_run_does_not_read_questions_or_load_qwen(self):
        output = io.StringIO()
        with (patch.object(run_stage_c, "read_questions",
                           side_effect=AssertionError("questions must not be read")),
              patch.object(run_stage_c, "load_local_retrieval_provider",
                           side_effect=AssertionError("model must not be loaded")),
              redirect_stdout(output)):
            result = run_stage_c.main([])

        self.assertEqual(result, 0)
        self.assertIn("requests=0 profile_reads=0", output.getvalue())
        self.assertIn(
            "retrieval_mode=vector provider=Qwen3-Embedding-0.6B + "
            "Qwen3-Reranker-0.6B 本地支持性检索",
            output.getvalue(),
        )
        self.assertIn("model_loaded=no", output.getvalue())

    def test_local_embedding_preflight_failure_is_nonzero_without_keyword_fallback(self):
        root = Path(self.temp.name)
        frozen = root / "synthetic-frozen.sqlite3"
        frozen.write_text("synthetic placeholder", encoding="utf-8")
        questions = [{
            "id": "SYN-VEC-01", "category": "合成", "tag": "合成",
            "text": "夜里宿舍声音怎么协调？",
        }]

        class BrokenProvider:
            def embed_query(self, _text):
                raise RuntimeError("synthetic vector failure")

            def embed_documents(self, _texts):
                raise AssertionError("query encoding should fail first")

        output = io.StringIO()
        with (patch.object(run_stage_c, "read_questions", return_value=questions),
              patch.object(run_stage_c, "FROZEN_V1", frozen),
              patch.object(
                  run_stage_c, "frozen_readonly_copy",
                  return_value=nullcontext([fictional_entry()]),
              ),
              patch.object(
                  run_stage_c, "load_local_retrieval_provider",
                  return_value=BrokenProvider(),
              ),
              patch.object(run_stage_c, "external_settings_disabled",
                           side_effect=AssertionError("settings check")),
              patch.object(run_stage_c, "StageCEvaluationAdapter") as adapter,
              redirect_stdout(output)):
            result = run_stage_c.main(["--preflight", "--local-embeddings"])

        self.assertEqual(result, 2)
        self.assertIn("retrieval_mode=vector", output.getvalue())
        self.assertIn("local_retrieval=unavailable", output.getvalue())
        self.assertNotIn("preflight_status=", output.getvalue())
        adapter.assert_not_called()

    def test_missing_local_qwen_stops_default_preflight_before_profile_read(self):
        output = io.StringIO()
        with (patch.object(run_stage_c, "read_questions", return_value=[]),
              patch.object(
                  run_stage_c, "load_local_retrieval_provider",
                  side_effect=run_stage_c.LocalRetrievalUnavailable(
                      "synthetic model missing"
                  ),
              ),
              patch.object(run_stage_c, "FROZEN_V1") as frozen,
              patch.object(run_stage_c, "external_settings_disabled",
                           side_effect=AssertionError("settings check")),
              redirect_stdout(output)):
            result = run_stage_c.main(["--preflight"])

        self.assertEqual(result, 2)
        self.assertIn("local_retrieval=unavailable", output.getvalue())
        self.assertIn("synthetic model missing", output.getvalue())
        self.assertNotIn("preflight_status=", output.getvalue())
        frozen.is_file.assert_not_called()


class BudgetLedgerValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def test_invalid_ledger_states_are_preserved_and_block_before_transport(self):
        cases = []
        for label, field, value in (
            ("negative", "spent_cny", "-1"),
            ("nonnumeric", "spent_cny", "not-money"),
            ("nan", "spent_cny", "NaN"),
            ("infinity", "reserved_cny", "Infinity"),
            ("negative_reserve", "reserved_cny", "-0.1"),
            ("wrong_budget", "budget_cny", "99"),
            ("over_budget", "spent_cny", "100.01"),
            ("wrong_type", "spent_cny", 1),
            ("wrong_calls", "calls", [{}]),
            ("wrong_policy", "policy", "old-policy"),
            ("wrong_blocked_type", "blocked", False),
        ):
            state = valid_state()
            state[field] = value
            cases.append((label, json.dumps(state)))
        missing = valid_state()
        del missing["reserved_cny"]
        cases.append(("missing_field", json.dumps(missing)))
        combined = valid_state()
        combined["spent_cny"] = "90"
        combined["reserved_cny"] = "11"
        cases.append(("combined_over_budget", json.dumps(combined)))
        cases.append(("corrupt_json", "{broken"))

        for label, content in cases:
            with self.subTest(label=label):
                path = Path(self.temp.name) / f"{label}.json"
                path.write_text(content, encoding="utf-8")
                original = path.read_bytes()
                transport = SequenceTransport([fake_response(supported_candidate())])
                adapter = StageCEvaluationAdapter("fictional-key", path,
                                                  transport=transport, live_enabled=True)
                with self.assertRaises(ClientError):
                    adapter.call(4, stage_payload([
                        {"id": "F-01", "status": "用户确认", "content": "虚构依据", "condition": ""}
                    ]))
                self.assertEqual(transport.calls, [])
                self.assertEqual(path.read_bytes(), original)

    def test_residual_lock_blocks_before_transport_and_remains_for_inspection(self):
        path = Path(self.temp.name) / "locked.json"
        path.write_text(json.dumps(valid_state()), encoding="utf-8")
        lock = path.with_suffix(path.suffix + ".lock")
        lock.write_text("stale", encoding="utf-8")
        transport = SequenceTransport([fake_response(unknown_candidate())])
        adapter = StageCEvaluationAdapter("fictional-key", path, transport=transport, live_enabled=True)
        with self.assertRaises(ClientError):
            adapter.call(4, stage_payload())
        self.assertEqual(transport.calls, [])
        self.assertEqual(lock.read_text(encoding="utf-8"), "stale")

    def test_residual_temporary_file_blocks_before_transport_and_is_preserved(self):
        path = Path(self.temp.name) / "pending.json"
        path.write_text(json.dumps(valid_state()), encoding="utf-8")
        temp_path = path.with_suffix(path.suffix + ".tmp")
        temp_path.write_text("unfinished", encoding="utf-8")
        transport = SequenceTransport([fake_response(unknown_candidate())])
        adapter = StageCEvaluationAdapter("fictional-key", path, transport=transport, live_enabled=True)
        with self.assertRaises(ClientError):
            adapter.call(4, stage_payload())
        self.assertEqual(transport.calls, [])
        self.assertEqual(temp_path.read_text(encoding="utf-8"), "unfinished")

    def test_valid_cumulative_ledger_and_call_history_validate_across_instances(self):
        path = Path(self.temp.name) / "cumulative.json"
        state = valid_state()
        state["spent_cny"] = "12.5"
        state["calls"] = [{
            "at": "2026-12-02T10:00:00+00:00",
            "requested_model_alias": MODEL,
            "response_model_alias": "legacy-response-model-text",
            "documented_version_mapping": "legacy-service-mapping-text",
            "version_mapping_checked_at": "legacy-service-time-text",
            "deployed_version": "legacy-deployment-text",
            "system_fingerprint": "legacy-service-fingerprint-text",
            "prompt_tokens": 20,
            "completion_tokens": 3,
            "estimated_cny_at_ceiling": "12.5",
        }]
        path.write_text(json.dumps(state), encoding="utf-8")
        original_bytes = path.read_bytes()
        reader = StageCEvaluationAdapter("fictional-key", path, live_enabled=True)
        self.assertEqual(reader.ledger.summary()["spent_cny"], "12.5")
        self.assertEqual(path.read_bytes(), original_bytes)
        transport = SequenceTransport([
            fake_response(unknown_candidate()),
            fake_response(unknown_candidate()),
        ])
        payload = stage_payload()
        first = StageCEvaluationAdapter("fictional-key", path, transport=transport, live_enabled=True)
        first.call(4, payload)
        after_first = json.loads(path.read_text(encoding="utf-8"))
        self.assertGreater(Decimal(after_first["spent_cny"]), Decimal("12.5"))
        legacy = after_first["calls"][0]
        self.assertEqual(legacy["estimated_cny_at_ceiling"], "12.5")
        self.assertEqual(legacy["response_model_alias"], "未核实")
        self.assertEqual(legacy["documented_version_mapping"], "未核实")
        self.assertEqual(legacy["version_mapping_checked_at"], "未核实")
        self.assertEqual(legacy["deployed_version"], "未核实")
        self.assertEqual(legacy["system_fingerprint"], "已返回，未记录原值")
        persisted = path.read_text(encoding="utf-8")
        for raw in ("legacy-response-model-text", "legacy-service-mapping-text",
                    "legacy-service-time-text", "legacy-deployment-text",
                    "legacy-service-fingerprint-text"):
            self.assertNotIn(raw, persisted)
        second = StageCEvaluationAdapter("fictional-key", path, transport=transport, live_enabled=True)
        second.call(4, payload)
        after_second = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(len(after_second["calls"]), 3)
        self.assertGreater(Decimal(after_second["spent_cny"]), Decimal(after_first["spent_cny"]))

    def test_socket_sentinel_covers_stage_c_fake_transport(self):
        path = Path(self.temp.name) / "offline.json"
        transport = SequenceTransport([fake_response(unknown_candidate())])
        adapter = StageCEvaluationAdapter("fictional-key", path, transport=transport, live_enabled=True)
        with (patch.object(socket, "socket", side_effect=AssertionError("network socket")) as create_socket,
              patch.object(socket, "create_connection", side_effect=AssertionError("connect")) as connect,
              patch.object(socket, "getaddrinfo", side_effect=AssertionError("dns")) as dns,
              patch.object(urllib.request, "urlopen", side_effect=AssertionError("urllib")) as urlopen):
            adapter.call(4, stage_payload())
        create_socket.assert_not_called()
        connect.assert_not_called()
        dns.assert_not_called()
        urlopen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
