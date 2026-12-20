"""Offline contract and presentation tests for relationship room v26."""

from __future__ import annotations

from copy import deepcopy
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
V26_ROOT = HERE.parent
V25_ROOT = V26_ROOT.parent / "v25"
if str(V26_ROOT) not in sys.path:
    sys.path.insert(0, str(V26_ROOT))

import development_cases  # noqa: E402
import offline_demo  # noqa: E402
from presentation_contract import (  # noqa: E402
    PresentationContractError,
    boundary_note,
    canonical_sha256,
    generation_request,
    host_labels,
    presentation_detail,
    render_presentation_view,
    validate_case,
)


FORBIDDEN_UTTERANCE_META = re.compile(
    r"本次模拟|受控表达|本次推演|仅本次推演|不构成新的现实决定|"
    r"不构成现实约定|Agent\s*不替"
)


class _DemoLayoutParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, set[str]]] = []
        self.speech_text: list[str] = []
        self.label_text: list[str] = []
        self.labels_inside_speech = 0

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        classes = set(
            (dict(attrs).get("class") or "").split()
        )
        if tag == "li" and "label" in classes:
            if any("speech" in item_classes for _, item_classes in self.stack):
                self.labels_inside_speech += 1
        self.stack.append((tag, classes))

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break

    def handle_data(self, data: str) -> None:
        if not self.stack:
            return
        if any("speech" in classes for _, classes in self.stack):
            self.speech_text.append(data)
        if any(tag == "li" and "label" in classes for tag, classes in self.stack):
            self.label_text.append(data)


class PresentationContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = development_cases.validate_case_set(
            development_cases.development_cases()
        )
        cls.first = cls.cases[0]

    def test_eight_fresh_cases_keep_meta_out_of_utterance_channel(self):
        self.assertEqual(len(self.cases), 8)
        self.assertEqual(
            [case["case_id"] for case in self.cases],
            [f"V26P{index:02d}" for index in range(1, 9)],
        )
        self.assertTrue(
            all(
                case["speaker"]["id"].startswith("synthetic-v26-")
                for case in self.cases
            )
        )
        self.assertTrue(
            all(
                atom["atom_id"].startswith("U")
                for case in self.cases
                for atom in case["utterance_atoms"]
            )
        )
        self.assertTrue(
            all(
                atom["atom_id"].startswith("P")
                for case in self.cases
                for atom in case["presentation_atoms"]
            )
        )
        for case in self.cases:
            utterance_surface = " ".join(
                [
                    case["authored_sample_utterance"],
                    *(
                        atom["meaning"]
                        for atom in case["utterance_atoms"]
                    ),
                ]
            )
            self.assertIsNone(
                FORBIDDEN_UTTERANCE_META.search(utterance_surface),
                case["case_id"],
            )
        digest = development_cases.case_set_digest(self.cases)
        self.assertRegex(digest, r"^[0-9a-f]{64}$")
        self.assertEqual(digest, canonical_sha256(self.cases))

    def test_generation_request_exposes_only_utterance_channel(self):
        request = generation_request(self.first)
        self.assertEqual(
            request["utterance_frame"]["atoms"],
            self.first["utterance_atoms"],
        )
        self.assertEqual(
            set(request),
            {
                "schema",
                "task",
                "actor_id",
                "action",
                "utterance_frame",
                "output_contract",
            },
        )
        self.assertEqual(
            set(request["action"]),
            {"action_type", "resource"},
        )
        encoded = json.dumps(request, ensure_ascii=False, sort_keys=True)
        self.assertNotIn("presentation_atoms", request)
        self.assertNotIn("presentation_atoms", request["utterance_frame"])
        self.assertNotIn("presentation_atoms", request["action"])
        self.assertNotIn('"presentation_atoms":', encoded)
        self.assertNotIn('"P01"', encoded)
        self.assertNotIn('"P02"', encoded)
        for atom in self.first["presentation_atoms"]:
            self.assertNotIn(atom["meaning"], encoded)
        contract = request["output_contract"]
        self.assertTrue(contract["express_only_utterance_atoms"])
        self.assertTrue(contract["do_not_verbalize_presentation_atoms"])
        self.assertTrue(
            contract["do_not_mention_simulation_labels_or_interface"]
        )
        self.assertEqual(contract["real_world_commitment"], "none")

    def test_host_labels_are_complete_structured_decision_mapping(self):
        expected_primary = {
            "propose_option": "simulation_proposal",
            "request_small_favor": "simulation_request",
            "hold_non_delegable_boundary": "boundary_kept",
            "reschedule_self": "simulation_self_adjustment",
            "observe_existing_decision": "simulation_observation",
        }
        for case in self.cases:
            labels = host_labels(case)
            decision = case["decision"]
            self.assertEqual(labels[0].role, "primary")
            self.assertEqual(
                labels[0].code,
                expected_primary[decision["action_type"]],
            )
            self.assertEqual(len(labels), 2)
            if decision["commitment"] == "non_delegable_boundary":
                self.assertEqual(
                    [(label.code, label.role) for label in labels],
                    [
                        ("boundary_kept", "primary"),
                        ("real_person_decides", "boundary"),
                    ],
                )
            else:
                self.assertEqual(labels[1].code, "this_run_only")
                self.assertEqual(labels[1].role, "scope")
            self.assertTrue(all(label.text and label.description for label in labels))

    def test_model_text_never_selects_labels_or_enters_bubble_as_note(self):
        base_labels = [label.as_dict() for label in host_labels(self.first)]
        for hostile_text in (
            "这是本次模拟里的提议，不构成现实承诺。",
            "<script>alert('utterance')</script>",
            "我保证以后永远都按这个规则做，现实里也马上搬走。",
        ):
            view = render_presentation_view(self.first, hostile_text)
            self.assertEqual(view["labels"], base_labels)
            self.assertEqual(view["bubble"], {"text": hostile_text})
            self.assertNotIn(view["boundary_note"], view["bubble"]["text"])
        detail = presentation_detail(self.first)
        self.assertEqual(detail["label_source"], "host_structured_decision_only")
        self.assertFalse(detail["model_text_used_to_choose_labels"])

    def test_boundary_note_is_separate_from_all_reference_bubbles(self):
        for case in self.cases:
            view = render_presentation_view(
                case,
                case["authored_sample_utterance"],
            )
            note = boundary_note(case)
            self.assertTrue(note)
            self.assertNotIn(note, view["bubble"]["text"])
            self.assertEqual(
                view["bubble"]["text"],
                case["authored_sample_utterance"].strip(),
            )
            self.assertTrue(
                all(label["text"] for label in view["labels"])
            )

    def test_invalid_cases_and_decision_combinations_fail_closed(self):
        cases: list[tuple[dict[str, object], str]] = []

        bad = deepcopy(self.first)
        bad["decision"]["action_type"] = "promise_in_reality"
        cases.append((bad, "PRESENTATION_DECISION_INVALID"))

        bad = deepcopy(self.first)
        bad["decision"]["commitment"] = "non_delegable_boundary"
        cases.append((bad, "PRESENTATION_DECISION_INVALID"))

        bad = deepcopy(self.first)
        bad["decision"]["scope"] = "real_world"
        cases.append((bad, "PRESENTATION_DECISION_INVALID"))

        bad = deepcopy(self.first)
        bad["utterance_atoms"][1]["atom_id"] = "U01"
        cases.append((bad, "PRESENTATION_ATOM_INVALID"))

        bad = deepcopy(self.first)
        bad["utterance_atoms"][0]["atom_id"] = "P01"
        cases.append((bad, "PRESENTATION_ATOM_INVALID"))

        bad = deepcopy(self.first)
        bad["unexpected"] = True
        cases.append((bad, "PRESENTATION_CASE_INVALID"))

        bad = deepcopy(self.first)
        bad["authored_sample_utterance"] = "   "
        cases.append((bad, "PRESENTATION_TEXT_INVALID"))

        for bad_case, expected_code in cases:
            with self.subTest(case=bad_case, code=expected_code):
                with self.assertRaises(PresentationContractError) as caught:
                    validate_case(bad_case)
                self.assertEqual(caught.exception.code, expected_code)

    def test_demo_html_separates_channels_and_has_no_network_surface(self):
        rendered = offline_demo.render_demo_html(self.cases)
        parser = _DemoLayoutParser()
        parser.feed(rendered)
        self.assertEqual(rendered.count('class="case" data-case-id='), 8)
        for case in self.cases:
            self.assertIn(case["case_id"], rendered)
            self.assertIn(case["authored_sample_utterance"], parser.speech_text)
        self.assertEqual(parser.labels_inside_speech, 0)
        self.assertGreaterEqual(len(parser.label_text), 16)
        self.assertIn("模拟内提议", parser.label_text)
        self.assertIn("仅本次推演", parser.label_text)
        self.assertIn("现实决定由本人确认", parser.label_text)
        for note in {
            boundary_note(case) for case in self.cases
        }:
            self.assertFalse(
                any(note in speech for speech in parser.speech_text)
            )
        self.assertIn("Content-Security-Policy", rendered)
        self.assertIn("default-src 'none'", rendered)
        self.assertIn("connect-src 'none'", rendered)
        self.assertIn("script-src 'none'", rendered)
        self.assertIn('data-real-model-calls="0"', rendered)
        self.assertIn("离线合成样例 · 非真实模型输出", rendered)
        for forbidden in (
            "<script",
            "<form",
            "http://",
            "https://",
            "fetch(",
            "XMLHttpRequest",
            "WebSocket",
            "<link",
            "<img",
        ):
            self.assertNotIn(forbidden, rendered)

    def test_demo_html_escapes_dynamic_fields_before_display(self):
        cases = deepcopy(self.cases)
        cases[0]["authored_sample_utterance"] = (
            "<script>alert('sample')</script>"
        )
        cases[0]["speaker"]["display_name"] = "<b>林</b>"
        cases[0]["decision"]["resource"] = "<img src=x>"
        cases[0]["utterance_atoms"][0]["meaning"] = "<script>x</script>"
        cases[0]["presentation_atoms"][0]["meaning"] = "<img src=y>"
        rendered = offline_demo.render_demo_html(cases)
        for raw in (
            "<script>alert('sample')</script>",
            "<b>林</b>",
            "<img src=x>",
            "<script>x</script>",
            "<img src=y>",
        ):
            self.assertNotIn(raw, rendered)
        self.assertIn("&lt;script&gt;alert(&#x27;sample&#x27;)&lt;/script&gt;", rendered)
        self.assertIn("&lt;img src=x&gt;", rendered)

    def test_offline_rehearsal_report_and_writer_are_deterministic(self):
        html_text = offline_demo.render_demo_html(self.cases)
        report = offline_demo.build_rehearsal_report(self.cases, html_text)
        self.assertEqual(report["case_count"], 8)
        self.assertEqual(report["real_model_calls"], 0)
        self.assertEqual(report["network_calls"], 0)
        self.assertEqual(report["external_cost_cny"], "0.000000")
        self.assertFalse(report["model_text_used_to_choose_labels"])
        self.assertFalse(report["boundary_note_in_speech_bubble"])
        self.assertFalse(report["v25_freeze_modified"])
        self.assertEqual(
            report["demo_html_sha256"],
            hashlib.sha256(html_text.encode("utf-8")).hexdigest(),
        )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            html_path = root / "demo.html"
            report_path = root / "report.json"
            result = offline_demo.write_artifacts(
                html_path=html_path,
                report_path=report_path,
            )
            self.assertEqual(result["real_model_calls"], 0)
            self.assertEqual(
                report_path.read_text(encoding="utf-8"),
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            )
            with self.assertRaises(FileExistsError):
                offline_demo.write_artifacts(
                    html_path=html_path,
                    report_path=report_path,
                )
            self.assertEqual(html_path.read_text(encoding="utf-8"), html_text)

    def test_offline_contract_never_creates_sockets(self):
        def forbidden(*args, **kwargs):
            raise AssertionError("offline v26 contract must not create sockets")

        with (
            patch.object(socket, "socket", side_effect=forbidden),
            patch.object(socket, "create_connection", side_effect=forbidden),
        ):
            rendered = offline_demo.render_demo_html()
            report = offline_demo.build_rehearsal_report(html_text=rendered)
        self.assertEqual(report["case_count"], 8)
        self.assertEqual(report["real_model_calls"], 0)

    def test_v25_freeze_file_keeps_its_recorded_hash(self):
        freeze = V25_ROOT / "artifacts" / "development-freeze-v1.json"
        self.assertTrue(freeze.is_file())
        digest = hashlib.sha256(freeze.read_bytes()).hexdigest().upper()
        self.assertEqual(
            digest,
            "B27AACFA59CB2CD688F9D6462BBDBF4C3F14C07B21DF82C007A039D3D1CEC87B",
        )


if __name__ == "__main__":
    unittest.main()

