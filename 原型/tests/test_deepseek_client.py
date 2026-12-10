"""Offline DeepSeek boundary tests. All profile rows and HTTP responses are fictional."""

from contextlib import closing
from contextlib import redirect_stdout
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_stage_c
from deepseek_client import (
    BUDGET_CNY, DOCUMENTED_VERSION_MAPPING, FINGERPRINT_RETURNED, MODEL,
    LEGACY_FLASH_POLICY_FINGERPRINT, POLICY_FINGERPRINT, BudgetLedger,
    ClientError, DeepSeekAdapter, MAX_OUTPUT_TOKENS, StageCEvaluationAdapter,
)
from model_rules import NATURAL_RESPONSE_PROTOCOL
from profile_fields import SCENE, Entry
from storage import Storage


def payload():
    return {"scene": SCENE, "question": "虚构题：怎样协调公共桌面？",
            "response_protocol": NATURAL_RESPONSE_PROTOCOL,
            "rules": "这段额外内容不能发出。", "user_answer": "虚构回答不得发送",
            "history": "虚构历史不得发送", "entries": [
                {"id": "F-01", "status": "用户确认", "content": "希望先商量桌面用途",
                 "condition": "课程讨论时", "source_ref": "私人来源定位",
                 "valid_until": "2030-01-01", "name": "虚构标识"}]}


def response(*, candidate=None, model=MODEL, usage=None, fingerprint="fake-fingerprint"):
    candidate = candidate or {"segments": [{
        "text": "希望先商量桌面用途。", "status": "confirmed",
        "evidence_ids": ["F-01"], "uncertainty": "",
    }], "follow_up": None}
    return json.dumps({"model": model, "system_fingerprint": fingerprint,
                       "choices": [{"message": {"content": json.dumps(candidate, ensure_ascii=False)},
                                    "finish_reason": "stop"}],
                       "usage": usage or {"prompt_tokens": 88, "completion_tokens": 14}},
                      ensure_ascii=False).encode("utf-8")


class MockTransport:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def post(self, url, body, headers, timeout):
        self.calls.append((url, body, headers, timeout))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class DeepSeekClientTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ledger_path = Path(self.temp.name) / "ledger.json"

    def client(self, transport, *, live=True):
        return DeepSeekAdapter("fictional-test-secret", self.ledger_path,
                               transport=transport, live_enabled=live)

    def test_live_is_opt_in_and_only_point4_is_accepted(self):
        transport = MockTransport(response())
        dry = self.client(transport, live=False)
        with self.assertRaises(ClientError):
            dry.call(4, payload())
        live = self.client(transport)
        for point in (1, 2, 3, 5):
            with self.subTest(point=point), self.assertRaises(ClientError):
                live.call(point, payload())
        empty = payload()
        empty["entries"] = []
        with self.assertRaises(ClientError):
            live.call(4, empty)
        self.assertEqual(transport.calls, [])

    def test_payload_minimization_and_no_secret_in_ledger(self):
        transport = MockTransport(response())
        client = self.client(transport)
        result = client.call(4, payload())
        self.assertEqual(result["segments"][0]["evidence_ids"], ["F-01"])
        url, raw, headers, timeout = transport.calls[0]
        request = json.loads(raw)
        user_payload = json.loads(request["messages"][1]["content"])
        self.assertEqual(set(user_payload), {"scene", "question", "entries"})
        self.assertEqual(set(user_payload["entries"][0]), {"id", "status", "content", "condition"})
        self.assertEqual(request["response_format"], {"type": "json_object"})
        self.assertEqual(request["thinking"], {"type": "disabled"})
        self.assertEqual(request["max_tokens"], MAX_OUTPUT_TOKENS)
        self.assertEqual(url, "https://api.deepseek.com/chat/completions")
        self.assertEqual(headers["Authorization"], "Bearer fictional-test-secret")
        ledger_text = self.ledger_path.read_text(encoding="utf-8")
        self.assertNotIn("fictional-test-secret", ledger_text)
        self.assertNotIn("虚构回答不得发送", ledger_text)
        self.assertNotIn("虚构历史不得发送", raw.decode("utf-8"))
        self.assertNotIn("虚构标识", raw.decode("utf-8"))
        self.assertNotIn("私人来源定位", raw.decode("utf-8"))
        self.assertEqual(timeout, 30)

    def test_fake_transport_call_has_zero_socket_events(self):
        transport = MockTransport(response())
        client = self.client(transport)
        with (patch.object(socket, "socket", side_effect=AssertionError("socket")) as create_socket,
              patch.object(socket, "create_connection", side_effect=AssertionError("connect")) as connect,
              patch.object(socket, "getaddrinfo", side_effect=AssertionError("dns")) as dns):
            client.call(4, payload())
        create_socket.assert_not_called()
        connect.assert_not_called()
        dns.assert_not_called()
        self.assertEqual(len(transport.calls), 1)

    def test_response_schema_is_strict(self):
        bad_candidates = (
            {"segments": [], "follow_up": None},
            {"segments": [{"text": "x", "status": "confirmed", "evidence_ids": ["F-01"],
                           "uncertainty": "", "extra": "不得返回"}], "follow_up": None},
            {"segments": [{"text": "x", "status": "unknown", "evidence_ids": [],
                           "uncertainty": "未知"}], "follow_up": None},
            {"segments": [{"text": "x", "status": "confirmed", "evidence_ids": ["F-01", "F-01"],
                           "uncertainty": ""}], "follow_up": None},
        )
        for candidate in bad_candidates:
            with self.subTest(candidate=candidate):
                path = Path(self.temp.name) / f"bad-{len(list(Path(self.temp.name).glob('bad-*')))}.json"
                transport = MockTransport(response(candidate=candidate))
                client = DeepSeekAdapter("secret", path, transport=transport, live_enabled=True)
                with self.assertRaises(ClientError):
                    client.call(4, payload())
                state = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(len(state["calls"]), 1)

    def test_missing_usage_or_model_mismatch_blocks_later_calls(self):
        cases = (
            response(usage=None).replace(b'"usage": {"prompt_tokens": 88, "completion_tokens": 14}', b'"usage": null'),
            response(model="unexpected-model"),
        )
        for index, raw in enumerate(cases):
            with self.subTest(index=index):
                path = Path(self.temp.name) / f"blocked-{index}.json"
                transport = MockTransport(raw)
                client = DeepSeekAdapter("secret", path, transport=transport, live_enabled=True)
                with self.assertRaises(ClientError):
                    client.call(4, payload())
                with self.assertRaises(ClientError):
                    client.call(4, payload())
                self.assertEqual(len(transport.calls), 1)
                self.assertTrue(json.loads(path.read_text(encoding="utf-8"))["blocked"])

    def test_model_and_fingerprint_are_normalized_before_metadata_or_ledger_write(self):
        raw_model = "untrusted-service-model-text"
        raw_fingerprint = "untrusted-service-fingerprint-text"
        wrong_path = Path(self.temp.name) / "wrong-model.json"
        wrong = DeepSeekAdapter(
            "fictional-secret", wrong_path,
            transport=MockTransport(response(model=raw_model, fingerprint=raw_fingerprint)),
            live_enabled=True,
        )
        with self.assertRaises(ClientError) as error:
            wrong.call(4, payload())
        self.assertNotIn(raw_model, str(error.exception))
        self.assertNotIn(raw_fingerprint, str(error.exception))
        wrong_state = json.loads(wrong_path.read_text(encoding="utf-8"))
        wrong_call = wrong_state["calls"][0]
        self.assertEqual(wrong_call["status"], "settled_unverified")
        self.assertGreater(Decimal(wrong_call["estimated_cny_at_ceiling"]), Decimal("0"))
        self.assertEqual(wrong.last_metadata["response_model_alias"], "未核实")
        self.assertEqual(wrong.last_metadata["system_fingerprint"], FINGERPRINT_RETURNED)
        self.assertNotIn(raw_model, wrong_path.read_text(encoding="utf-8"))
        self.assertNotIn(raw_fingerprint, wrong_path.read_text(encoding="utf-8"))

        valid_path = Path(self.temp.name) / "valid-model.json"
        valid = DeepSeekAdapter(
            "fictional-secret", valid_path,
            transport=MockTransport(response(fingerprint=raw_fingerprint)), live_enabled=True,
        )
        valid.call(4, payload())
        self.assertEqual(valid.last_metadata["response_model_alias"], MODEL)
        self.assertEqual(valid.last_metadata["system_fingerprint"], FINGERPRINT_RETURNED)
        valid_ledger = valid_path.read_text(encoding="utf-8")
        self.assertNotIn(raw_fingerprint, valid_ledger)

    def test_known_usage_is_charged_when_candidate_shape_is_bad(self):
        path = Path(self.temp.name) / "bad-candidate.json"
        transport = MockTransport(response(candidate={"segments": "坏结构", "follow_up": None}))
        client = DeepSeekAdapter("secret", path, transport=transport, live_enabled=True)
        with self.assertRaises(ClientError):
            client.call(4, payload())
        state = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(len(state["calls"]), 1)
        self.assertEqual(state["blocked"], "")

    def test_timeout_is_not_retried_and_locks_unknown_budget_state(self):
        transport = MockTransport(TimeoutError("fictional timeout"))
        client = self.client(transport)
        with self.assertRaises(ClientError):
            client.call(4, payload())
        with self.assertRaises(ClientError):
            client.call(4, payload())
        self.assertEqual(len(transport.calls), 1)
        self.assertTrue(json.loads(self.ledger_path.read_text(encoding="utf-8"))["blocked"])

    def test_budget_exhaustion_blocks_before_transport(self):
        self.ledger_path.write_text(json.dumps({
            "policy": POLICY_FINGERPRINT, "budget_cny": str(BUDGET_CNY),
            "spent_cny": str(BUDGET_CNY), "reserved_cny": "0", "blocked": "", "calls": [],
        }), encoding="utf-8")
        transport = MockTransport(response())
        with self.assertRaises(ClientError):
            self.client(transport).call(4, payload())
        self.assertEqual(transport.calls, [])

    def test_usage_accumulates_across_client_instances(self):
        transport = MockTransport(response())
        first = self.client(transport)
        first.call(4, payload())
        before = json.loads(self.ledger_path.read_text(encoding="utf-8"))["spent_cny"]
        second = self.client(transport)
        second.call(4, payload())
        state = json.loads(self.ledger_path.read_text(encoding="utf-8"))
        self.assertEqual(len(state["calls"]), 2)
        self.assertGreater(Decimal(state["spent_cny"]), Decimal(before))

    def test_old_flash_ledger_remains_in_the_same_cumulative_budget(self):
        self.ledger_path.write_text(json.dumps({
            "policy": LEGACY_FLASH_POLICY_FINGERPRINT,
            "budget_cny": str(BUDGET_CNY),
            "spent_cny": "1.5",
            "reserved_cny": "0",
            "blocked": "",
            "calls": [{
                "at": "2026-12-07T00:00:00+00:00",
                "requested_model_alias": "deepseek-flash",
                "response_model_alias": "deepseek-flash",
                "documented_version_mapping": "DeepSeek-V4.1-Flash-1017",
                "version_mapping_checked_at": "2026-12-02",
                "deployed_version": "未核实",
                "system_fingerprint": FINGERPRINT_RETURNED,
                "prompt_tokens": 10,
                "completion_tokens": 5,
                "estimated_cny_at_ceiling": "1.5",
            }],
        }, ensure_ascii=False), encoding="utf-8")
        ledger = BudgetLedger(self.ledger_path)
        ledger.reserve(Decimal("0.1"), "f" * 32)
        state = json.loads(self.ledger_path.read_text(encoding="utf-8"))
        self.assertEqual(state["spent_cny"], "1.5")
        self.assertEqual(state["reserved_cny"], "0.1")
        self.assertEqual(state["calls"][0]["response_model_alias"], "deepseek-flash")
        self.assertEqual(
            state["calls"][0]["documented_version_mapping"],
            "DeepSeek-V4.1-Flash-1017",
        )


class StageCPreparationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def test_question_counts_and_blind_mapping(self):
        initial_rows = ["| ID | 类别 | 合成题面 | 标签 |", "| --- | --- | --- | --- |"]
        for category_index, category in enumerate(run_stage_c.CATEGORIES):
            for category_offset in range(4):
                question_id = 1 + category_index * 4 + category_offset
                initial_rows.append(
                    f"| C{question_id:02d} | {category} | 合成问题 {question_id} | 首轮 |"
                )
        initial_path = Path(self.temp.name) / "synthetic-initial.md"
        initial_path.write_text("\n".join(initial_rows), encoding="utf-8")
        initial = run_stage_c.read_questions(initial_path)
        self.assertEqual(len(initial), 20)

        rows = ["| ID | 类别 | 合成题面 | 标签 |", "| --- | --- | --- | --- |"]
        for category_index, category in enumerate(run_stage_c.CATEGORIES):
            for category_offset in range(2):
                question_id = 21 + category_index * 2 + category_offset
                rows.append(
                    f"| C{question_id:02d} | {category} | 合成问题 {question_id} | 阶段 D 复测预留 |"
                )
        reserve_path = Path(self.temp.name) / "synthetic-reserve.md"
        reserve_path.write_text("\n".join(rows), encoding="utf-8")
        reserve = run_stage_c.read_reserve_questions(reserve_path)
        self.assertEqual(len(reserve), 10)
        self.assertEqual([row["id"] for row in reserve], [f"C{i:02}" for i in range(21, 31)])
        self.assertEqual(
            [sum(row["category"] == category for row in reserve)
             for category in run_stage_c.CATEGORIES],
            [2] * len(run_stage_c.CATEGORIES),
        )
        self.assertTrue(all(row["tag"] == "阶段 D 复测预留" for row in reserve))

        class Reverse:
            @staticmethod
            def shuffle(items):
                items.reverse()

        order, mapping = run_stage_c.blind_pair_order(Reverse())
        self.assertEqual(order, ["乙", "甲"])
        self.assertEqual(mapping, {"乙": "R", "甲": "K"})

    def test_default_entry_is_dry_run_without_profile_or_secret_access(self):
        with (patch.object(run_stage_c, "external_settings_disabled", side_effect=AssertionError("settings read")),
              patch.object(run_stage_c, "frozen_readonly_copy", side_effect=AssertionError("profile read")),
              patch.object(run_stage_c, "read_questions", side_effect=AssertionError("question file read")) as read_questions,
              patch.object(run_stage_c, "read_reserve_questions", side_effect=AssertionError("reserve question read")) as read_reserve_questions,
              patch.object(run_stage_c.getpass, "getpass", side_effect=AssertionError("secret prompt")),
              patch.object(urllib.request, "urlopen", side_effect=AssertionError("network")),
              patch.object(socket, "socket", side_effect=AssertionError("socket")),
              patch.object(socket, "create_connection", side_effect=AssertionError("connect")),
              patch.object(socket, "getaddrinfo", side_effect=AssertionError("dns"))):
            self.assertEqual(run_stage_c.main([]), 0)
        read_questions.assert_not_called()
        read_reserve_questions.assert_not_called()

    def test_frozen_copy_is_read_only_and_source_metadata_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "fictional-frozen.sqlite3"
            with closing(Storage(str(source))) as store:
                store.add_entry(Entry("", "虛构偏好", "偏好", "模型推断", "虚构访谈", "F-01", "",
                                      SCENE, "", "中", "低", "未确认", source_scope="虚构范围"))
            before = hashlib.sha256(source.read_bytes()).hexdigest()
            before_mtime = source.stat().st_mtime_ns
            with run_stage_c.frozen_readonly_copy(source) as entries:
                self.assertEqual(len(entries), 1)
                self.assertEqual(entries[0].source_ref, "F-01")
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), before)
            self.assertEqual(source.stat().st_mtime_ns, before_mtime)
            self.assertTrue(run_stage_c.external_settings_disabled(source))

    def test_missing_formal_settings_database_means_unchanged_default_off(self):
        missing = Path(self.temp.name) / "not-created.sqlite3"
        self.assertTrue(run_stage_c.external_settings_disabled(missing))
        self.assertFalse(missing.exists())

    def test_live_runner_uses_stage_c_empty_evidence_alpha_and_keeps_mapping_local(self):
        root = Path(self.temp.name)
        appdata = root / "appdata"
        appdata.mkdir()
        settings = appdata / "profile.sqlite3"
        frozen = root / "frozen.sqlite3"
        content = "希望先商量宿舍关灯时间"
        with closing(Storage(str(settings))) as store:
            store.add_entry(Entry("", content, "偏好", "模型推断", "虚构访谈", "F-LIVE", "",
                                  SCENE, "", "中", "低", "未确认", source_scope="虚构范围"))
        with closing(Storage(str(frozen))) as store:
            entry_id = store.add_entry(Entry("", content, "偏好", "模型推断", "虚构访谈", "F-LIVE", "",
                                             SCENE, "", "中", "低", "未确认", source_scope="虚构范围"))

        class FakeModelAdapter:
            def __init__(self):
                self.calls = []
                self.last_metadata = {}

            def call(self, point, request):
                self.calls.append((point, request))
                self.last_metadata = {"request_started": True, "requested_model_alias": MODEL,
                                      "response_model_alias": MODEL,
                                      "documented_version_mapping": DOCUMENTED_VERSION_MAPPING,
                                      "deployed_version": "未核实",
                                      "system_fingerprint": "fictional", "prompt_tokens": 10,
                                      "completion_tokens": 5}
                if not request["entries"]:
                    return {"segments": [{
                        "text": "目前资料不足，尚未确认这项偏好。", "status": "unknown",
                        "evidence_ids": [], "uncertainty": "现有资料没有说明。",
                    }], "follow_up": "你希望本人优先考虑哪项安排？"}
                item = request["entries"][0]
                status = "confirmed" if item["status"] == "用户确认" else "inference"
                return {"segments": [{
                    "text": item["content"] + "。", "status": status,
                    "evidence_ids": [item["id"]],
                    "uncertainty": "" if status == "confirmed" else "这是一项有限推断。",
                }], "follow_up": None}

        fake = FakeModelAdapter()
        q = {"id": "C01", "category": "个人事实", "tag": "首轮",
             "text": "宿舍关灯时间怎么商量？"}
        output = io.StringIO()
        with (patch.object(run_stage_c, "FROZEN_V1", frozen),
              patch.object(run_stage_c, "_appdata_dir", return_value=appdata),
              patch.object(run_stage_c, "StageCEvaluationAdapter", return_value=fake),
              redirect_stdout(output)):
            run_stage_c.run_live([q], "fictional-key", root / "ledger.json")
        self.assertEqual(len(fake.calls), 2)
        self.assertTrue(all(call[0] == 4 for call in fake.calls))
        requests = [call[1] for call in fake.calls]
        self.assertEqual(sorted(len(request["entries"]) for request in requests), [0, 1])
        for request in requests:
            self.assertNotIn("condition", request)
            self.assertNotIn("condition_mapping", request)
            self.assertNotIn("blind_code", request)
        beta_request = next(request for request in requests if request["entries"])
        self.assertEqual([item["id"] for item in beta_request["entries"]], [entry_id])
        rendered = output.getvalue()
        self.assertIn("本机渲染（依据不足，非模型正文）", rendered)
        self.assertIn("模型通过，本机渲染：", rendered)
        self.assertNotIn("模型输出：", rendered)
        records = [json.loads(line) for line in (appdata / "stage_c_runs.jsonl").read_text(encoding="utf-8").splitlines()]
        record_text = json.dumps(records, ensure_ascii=False)
        self.assertEqual({row["condition"] for row in records}, {"甲", "乙"})
        self.assertTrue(all("C01" == row["question_id"] for row in records))
        self.assertTrue(all(content not in json.dumps(row, ensure_ascii=False) for row in records))
        self.assertNotIn("fictional-key", record_text)
        self.assertNotIn("source_ref", record_text)
        self.assertNotIn("user_answer", record_text)
        self.assertNotIn("history", record_text)
        alpha = next(row for row in records if row["condition"] == "甲")
        beta = next(row for row in records if row["condition"] == "乙")
        self.assertTrue(alpha["request_attempted"])
        self.assertTrue(beta["request_attempted"])
        self.assertEqual(alpha["condition_mapping"], beta["condition_mapping"])
        self.assertEqual(alpha["deployed_version"], "未核实")
        self.assertEqual(alpha["response_model_alias"], MODEL)
        self.assertEqual(alpha["documented_version_mapping"], DOCUMENTED_VERSION_MAPPING)


if __name__ == "__main__":
    unittest.main()
