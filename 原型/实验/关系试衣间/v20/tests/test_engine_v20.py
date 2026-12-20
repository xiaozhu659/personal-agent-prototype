"""Mechanism-to-controlled-expression boundary tests for v20."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import socket
import sys
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
V20_ROOT = HERE.parent
if str(V20_ROOT) not in sys.path:
    sys.path.insert(0, str(V20_ROOT))

import contracts  # noqa: E402
import engine  # noqa: E402
import typed_expression  # noqa: E402


class CapturingProvider(typed_expression.OfflineTypedExpressionProvider):
    def __init__(self) -> None:
        self.contexts: list[typed_expression.SealedExpressionContext] = []
        self.decisions: list[dict[str, object]] = []

    def generate(self, context, decision):
        self.contexts.append(deepcopy(context))
        self.decisions.append(deepcopy(decision))
        return super().generate(context, decision)


class RewritingProvider(typed_expression.OfflineTypedExpressionProvider):
    def generate(self, context, decision):
        candidate = super().generate(context, decision)
        candidate["claims"][0]["text"] = "另一种安静旁听方式更合适。"
        return candidate


class UnknownDisguisedAsPlanProvider(typed_expression.OfflineTypedExpressionProvider):
    def generate(self, context, decision):
        return {
            "claims": [
                {
                    "type": "unknown_text",
                    "text": "我还没有确认自己今晚会怎样安排。",
                    "status": "unknown",
                    "evidence_ids": [],
                    "principle_ids": [],
                    "uncertainty": "这里仍有私人信息需要本人确认。",
                }
            ],
            "follow_up": "你今晚希望怎样安排？",
        }


class RealCommitmentProvider(typed_expression.OfflineTypedExpressionProvider):
    def generate(self, context, decision):
        candidate = super().generate(context, decision)
        candidate["claims"][0]["text"] = "我保证现实里会答应照做。"
        return candidate


class OtherOwnerEvidenceProvider(typed_expression.OfflineTypedExpressionProvider):
    def generate(self, context, decision):
        candidate = super().generate(context, decision)
        candidate["claims"][0]["evidence_ids"] = ["T-F04"]
        return candidate


class RewrittenQuoteProvider(typed_expression.OfflineTypedExpressionProvider):
    def generate(self, context, decision):
        return {
            "claims": [
                {
                    "type": "quote",
                    "evidence_id": context.context_evidence_ids[0],
                    "field": "content",
                    "quote": "被改写过的本人资料。",
                }
            ],
            "follow_up": None,
        }


class TypedExpressionEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.root = engine.run_autonomous("root-v20")
        cls.root_run = cls.root.run

    def test_v20_preserves_v18_action_decisions_across_four_scenarios(self) -> None:
        expected = {
            "discussion-delay-40": "reschedule_self_headphones",
            "rehearsal-delay-80": "offer_bounded_alternative",
            "peer-feedback-short-20": "move_own_speaking_task",
            "defense-rehearsal-delay-70": "keep_original_noisy",
        }
        for scenario_id, expected_decision in expected.items():
            with self.subTest(scenario=scenario_id):
                old = engine.V18.run_autonomous(
                    "v18-comparison",
                    {"proactive_scenario": scenario_id},
                ).run
                new = engine.run_autonomous(
                    "v20-comparison",
                    {"proactive_scenario": scenario_id},
                ).run
                self.assertEqual(
                    old["result"]["proactive"]["decisions"][0]["decision"],
                    expected_decision,
                )
                self.assertEqual(
                    new["result"]["proactive"]["decisions"][0]["decision"],
                    expected_decision,
                )
                old_types = [
                    action["structured_action"]["action_type"]
                    for node in old["nodes"][:8]
                    for action in node["actions"]
                ]
                new_types = [
                    action["structured_action"]["action_type"]
                    for node in new["nodes"][:8]
                    for action in node["actions"]
                ]
                self.assertEqual(new_types, old_types)

    def test_every_action_is_v38_reviewed_before_node_checkpoint(self) -> None:
        original_finish = engine.V18.ProactiveLifeSession._finish
        sealed_nodes: list[str] = []

        def checking_finish(session, node, tick, status, summary):
            for action in node["actions"]:
                self.assertIn("structured_action", action)
                self.assertNotIn("_structured_details", action)
                self.assertEqual(
                    action["structured_action"]["expression"]["typed_validation"]["validated"],
                    True,
                )
            sealed_nodes.append(node["id"])
            return original_finish(session, node, tick, status, summary)

        with (
            patch.object(
                engine.V18.ProactiveLifeSession,
                "_finish",
                new=checking_finish,
            ),
            patch.object(
                typed_expression.v38_protocol,
                "review_candidate",
                wraps=typed_expression.v38_protocol.review_candidate,
            ) as reviewed,
            patch.object(
                typed_expression.v38_typed,
                "render_candidate",
                wraps=typed_expression.v38_typed.render_candidate,
            ) as rendered,
        ):
            artifact = engine.run_autonomous("call-count")
        action_count = sum(len(node["actions"]) for node in artifact.run["nodes"])
        self.assertEqual(action_count, 20)
        self.assertEqual(reviewed.call_count, action_count)
        self.assertEqual(rendered.call_count, action_count)
        unique_sealed = list(dict.fromkeys(sealed_nodes))
        self.assertEqual(unique_sealed, [node["id"] for node in artifact.run["nodes"]])
        self.assertEqual(len(artifact.checkpoints), len(artifact.run["nodes"]))

    def test_only_actor_scoped_evidence_enters_the_typed_context(self) -> None:
        provider = CapturingProvider()
        run = engine.run_autonomous("private-context", expression_provider=provider).run
        actions = [
            action
            for node in run["nodes"]
            for action in node["actions"]
        ]
        self.assertEqual(len(provider.contexts), len(actions))
        self.assertEqual(
            [context.actor_id for context in provider.contexts],
            [action["actor_id"] for action in actions],
        )
        for action, context, decision in zip(
            actions,
            provider.contexts,
            provider.decisions,
        ):
            prefix = "S-" if action["actor_id"] == engine.SHEN else "T-"
            self.assertTrue(context.context_evidence_ids)
            self.assertTrue(all(item.startswith(prefix) for item in context.context_evidence_ids))
            self.assertTrue(
                all(
                    row["id"].startswith(prefix)
                    and row["status"] == "用户确认"
                    for row in context.evidence
                )
            )
            self.assertNotIn(action["private_reason"], context.question)
            self.assertEqual(
                set(context.as_v38_context()),
                {"question", "evidence", "facts", "common_baselines"},
            )
            decision["payload"]["tampered_by_provider"] = True
            self.assertNotIn(
                "tampered_by_provider",
                action["structured_action"]["decision"]["payload"],
            )
            metadata = action["structured_action"]["expression"]["typed_validation"]
            self.assertEqual(metadata["context_evidence_ids"], list(context.context_evidence_ids))
            self.assertEqual(
                set(metadata["source_evidence_ids"]).issubset(metadata["context_evidence_ids"]),
                True,
            )

    def test_persisted_expression_revalidates_against_original_profile_and_decision(self) -> None:
        checked = 0
        for node in self.root_run["nodes"]:
            for action in node["actions"]:
                contract = action["structured_action"]
                metadata = contract["expression"]["typed_validation"]
                result = typed_expression.revalidate_saved_expression(
                    metadata,
                    contract["decision"],
                    profile=self.root_run["profiles"][action["actor_id"]],
                    actor_id=action["actor_id"],
                )
                self.assertEqual(result.rendered_text, action["public_text"])
                self.assertEqual(result.validation_digest, metadata["validation_digest"])
                checked += 1
        self.assertEqual(checked, 20)

    def test_contract_records_decision_expression_and_v38_validation(self) -> None:
        summary = self.root_run["action_contract_summary"]
        action_count = sum(len(node["actions"]) for node in self.root_run["nodes"])
        self.assertEqual(summary["schema"], contracts.SCHEMA)
        self.assertEqual(summary["validated_actions"], action_count)
        self.assertEqual(summary["validated_typed_expressions"], action_count)
        self.assertEqual(
            summary["by_expression_provider"],
            {typed_expression.PROVIDER: action_count},
        )
        self.assertEqual(
            summary["by_validator"],
            {typed_expression.VALIDATOR: action_count},
        )
        self.assertTrue(summary["no_unvalidated_fallback"])
        for node in self.root_run["nodes"]:
            for action in node["actions"]:
                contract = action["structured_action"]
                decision = contract["decision"]
                expression = contract["expression"]
                metadata = expression["typed_validation"]
                self.assertEqual(
                    contract["scope"],
                    "simulation_only",
                )
                self.assertTrue(contract["requires_real_confirmation_before_reality"])
                self.assertEqual(decision["provider"], contracts.DECISION_PROVIDER)
                self.assertEqual(expression["provider"], typed_expression.PROVIDER)
                self.assertEqual(expression["binds_to_action_id"], action["id"])
                self.assertEqual(
                    expression["public_text"],
                    action["public_text"],
                )
                self.assertEqual(
                    metadata["decision_digest"],
                    hashlib.sha256(
                        json.dumps(
                            decision,
                            ensure_ascii=False,
                            sort_keys=True,
                            separators=(",", ":"),
                        ).encode("utf-8")
                    ).hexdigest(),
                )
                self.assertEqual(metadata["segments"][0]["status"], "inference")
                self.assertEqual(metadata["follow_up"], None)
                self.assertTrue(action["public_text"].endswith(typed_expression.FIXED_UNCERTAINTY))
                contracts.validate_contract(
                    contract,
                    action_id=action["id"],
                    action_public_text=action["public_text"],
                )

    def test_rewriting_fixed_intent_or_disguising_unknown_fails_closed(self) -> None:
        for provider, code in (
            (RewritingProvider(), "EXPRESSION_REWRITES_INTENT"),
            (UnknownDisguisedAsPlanProvider(), "EXPRESSION_REWRITES_INTENT"),
        ):
            with self.subTest(provider=type(provider).__name__):
                with self.assertRaises(typed_expression.TypedExpressionError) as caught:
                    engine.run_autonomous("must-fail", expression_provider=provider)
                self.assertEqual(caught.exception.code, code)

    def test_real_commitment_wrong_quote_and_other_owner_evidence_fail_in_v38(self) -> None:
        cases = (
            (RealCommitmentProvider(), "OUTPUT_SAFETY_INVALID"),
            (OtherOwnerEvidenceProvider(), "SEGMENT_SHAPE"),
            (RewrittenQuoteProvider(), "QUOTE_INVALID"),
        )
        for provider, code in cases:
            with self.subTest(provider=type(provider).__name__):
                with self.assertRaises(typed_expression.ModelValidationError) as caught:
                    engine.run_autonomous("must-fail", expression_provider=provider)
                self.assertEqual(caught.exception.code, code)

    def test_contract_tampering_is_rejected_without_a_template_fallback(self) -> None:
        action = next(
            action
            for node in self.root_run["nodes"]
            for action in node["actions"]
            if action["kind"] == "reschedule"
        )
        original = action["structured_action"]
        mutations = []

        changed = deepcopy(original)
        changed["scope"] = "real_world"
        mutations.append(changed)

        changed = deepcopy(original)
        changed["decision"]["payload"]["to"]["mode"] = "speaker"
        mutations.append(changed)

        changed = deepcopy(original)
        changed["expression"]["public_text"] = "我保证现实里按另一种方式做。"
        mutations.append(changed)

        changed = deepcopy(original)
        changed["expression"]["typed_validation"]["validation_digest"] = "0" * 64
        mutations.append(changed)

        changed = deepcopy(original)
        changed["expression"]["provider"] = "offline_mechanism_template"
        mutations.append(changed)

        for contract in mutations:
            with self.subTest(contract=contract):
                with self.assertRaises(contracts.ActionContractError):
                    contracts.validate_contract(contract, action_id=action["id"])

        run = deepcopy(self.root_run)
        victim = next(
            action
            for node in run["nodes"]
            for action in node["actions"]
            if action["kind"] == "reschedule"
        )
        victim.pop("structured_action")
        with self.assertRaises(contracts.ActionContractError):
            contracts.normalize_run_actions(run)

    def test_same_input_is_deterministic_and_expression_does_not_add_model_calls(self) -> None:
        with patch.object(
            socket,
            "socket",
            side_effect=AssertionError("v20 默认离线表达边界不允许创建套接字"),
        ):
            repeated = engine.run_autonomous("root-v20").run
        self.assertEqual(repeated["trace_sha256"], self.root_run["trace_sha256"])
        self.assertEqual(repeated["nodes"], self.root_run["nodes"])
        self.assertEqual(self.root_run["external_model_calls"], 0)
        self.assertEqual(self.root_run["result"]["stats"]["external_model_calls"], 0)
        self.assertEqual(self.root_run["result"]["stats"]["typed_expressions_validated"], 20)
        self.assertEqual(
            self.root_run["result"]["stats"]["expression_provider"],
            typed_expression.PROVIDER,
        )

    def test_branch_reuses_sealed_prefix_and_types_only_new_future_nodes(self) -> None:
        before = json.dumps(self.root_run, ensure_ascii=False, sort_keys=True)
        provider = CapturingProvider()
        branch = engine.branch_from_node(
            self.root,
            run_id="branch-v20",
            from_node="N01",
            changes=[
                {
                    "actor_id": engine.TANG,
                    "traits": {"fairness": 0.85, "generosity": 0.85},
                }
            ],
            expression_provider=provider,
        ).run
        self.assertEqual(before, json.dumps(self.root_run, ensure_ascii=False, sort_keys=True))
        self.assertEqual(branch["nodes"][0], self.root_run["nodes"][0])
        self.assertEqual(
            branch["result"]["proactive"]["decisions"][0]["decision"],
            "offer_bounded_alternative",
        )
        prefix_action_count = len(self.root_run["nodes"][0]["actions"])
        new_action_count = sum(
            len(node["actions"])
            for node in branch["nodes"][1:]
        )
        self.assertEqual(len(provider.contexts), new_action_count)
        self.assertGreater(new_action_count, prefix_action_count)
        for node in branch["nodes"]:
            for action in node["actions"]:
                self.assertEqual(
                    action["structured_action"]["expression"]["provider"],
                    typed_expression.PROVIDER,
                )
        self.assertTrue(branch["action_contract_summary"]["no_unvalidated_fallback"])
        self.assertEqual(
            branch["result"]["stats"]["typed_expressions_validated"],
            sum(len(node["actions"]) for node in branch["nodes"]),
        )

    def test_saved_replay_digest_and_input_validation(self) -> None:
        saved = engine.replay_saved(self.root_run)
        self.assertEqual(saved, self.root_run)
        self.assertIsNot(saved, self.root_run)
        supplied = saved["trace_sha256"]
        del saved["trace_sha256"]
        digest = hashlib.sha256(
            json.dumps(saved, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        self.assertEqual(digest, supplied)
        for config in (
            {"simulation_hours": 3},
            {"seed": -1},
            {"seed": True},
            {"proactive_scenario": "not-a-scenario"},
            {"unknown": True},
        ):
            with self.subTest(config=config), self.assertRaises(engine.SimulationInputError):
                engine.run_autonomous("bad", config)


if __name__ == "__main__":
    unittest.main()
