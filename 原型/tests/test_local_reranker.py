from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from local_reranker import (
    CLAIM_SUPPORT_INSTRUCTION, CONDITION_APPLICABILITY_INSTRUCTION,
    REQUIRED_MODEL_FILES, SUPPORT_INSTRUCTION, LocalRerankerProvider,
    LocalRerankerUnavailable, format_pair,
    missing_model_files,
)


class LocalRerankerProviderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.model_dir = Path(self.temp.name)
        for name in REQUIRED_MODEL_FILES:
            (self.model_dir / name).write_bytes(b"")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_missing_files_are_reported_without_loading_a_model(self):
        (self.model_dir / "model.safetensors").unlink()

        self.assertEqual(missing_model_files(self.model_dir), ["model.safetensors"])

    def test_pair_has_the_qwen_instruction_query_and_document_sections(self):
        pair = format_pair("是否接受临时留宿？", "没有确认过是否接受临时留宿。")

        self.assertIn(f"<Instruct>: {SUPPORT_INSTRUCTION}", pair)
        self.assertIn("can be used as evidence", SUPPORT_INSTRUCTION)
        self.assertIn("at least one relevant", SUPPORT_INSTRUCTION)
        self.assertIn("ordinary meaning", SUPPORT_INSTRUCTION)
        self.assertIn("<Query>: 是否接受临时留宿？", pair)
        self.assertIn("<Document>: 没有确认过是否接受临时留宿。", pair)

    def test_scores_are_cached_and_duplicate_documents_are_scored_once(self):
        scored_texts = []

        def scorer(texts):
            scored_texts.extend(texts)
            return [0.91 for _text in texts]

        provider = LocalRerankerProvider(self.model_dir, text_scorer=scorer)
        first = provider.score_support("虚构问题", ["相同文档", "相同文档"])
        second = provider.score_support("虚构问题", ["相同文档"])

        self.assertEqual(list(first), [0.91, 0.91])
        self.assertEqual(list(second), [0.91])
        self.assertEqual(len(scored_texts), 1)
        self.assertIn("<Document>: 相同文档", scored_texts[0])

    def test_claim_support_uses_the_claim_instruction_without_changing_retrieval(self):
        scored_texts = []

        def scorer(texts):
            scored_texts.extend(texts)
            return [0.91 for _text in texts]

        provider = LocalRerankerProvider(self.model_dir, text_scorer=scorer)
        self.assertEqual(list(provider.score_claim_support("虚构主张", ["虚构依据"])), [0.91])
        self.assertIn(f"<Instruct>: {CLAIM_SUPPORT_INSTRUCTION}", scored_texts[0])
        self.assertIn("<Query>: 虚构主张", scored_texts[0])
        self.assertIn("<Document>: 虚构依据", scored_texts[0])

    def test_condition_applicability_uses_its_own_generic_instruction(self):
        scored_texts = []

        def scorer(texts):
            scored_texts.extend(texts)
            return [0.93 for _text in texts]

        provider = LocalRerankerProvider(self.model_dir, text_scorer=scorer)
        scores = provider.score_condition_applicability(
            "虚构问题成立吗？",
            ["虚构条件甲"],
        )

        self.assertEqual(list(scores), [0.93])
        self.assertIn(
            f"<Instruct>: {CONDITION_APPLICABILITY_INSTRUCTION}",
            scored_texts[0],
        )

    def test_invalid_scores_fail_instead_of_becoming_evidence(self):
        provider = LocalRerankerProvider(
            self.model_dir, text_scorer=lambda _texts: [float("nan")],
        )

        with self.assertRaisesRegex(LocalRerankerUnavailable, "不在 0 到 1 之间"):
            provider.score_support("虚构问题", ["虚构文档"])

    def test_wrong_score_count_is_an_explicit_failure(self):
        provider = LocalRerankerProvider(
            self.model_dir, text_scorer=lambda _texts: [],
        )

        with self.assertRaisesRegex(LocalRerankerUnavailable, "分数数量不正确"):
            provider.score_support("虚构问题", ["虚构文档"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
