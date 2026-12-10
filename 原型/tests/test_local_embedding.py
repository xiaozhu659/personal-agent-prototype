from __future__ import annotations

import math
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import stage_c_pair_preflight
from local_embedding import (
    QUERY_INSTRUCTION, LocalEmbeddingProvider, _last_non_padding_indices,
    missing_model_files,
)
from profile_fields import SCENE, Entry, timestamp
from retrieval import VectorRetrievalUnavailable, search_entries


def entry(
    entry_id: str, content: str, *, scene: str = SCENE,
    category: str = "偏好", status: str = "用户确认", condition: str = "",
) -> Entry:
    return Entry(
        entry_id, content, category, status, "虚构测试", f"TEST-{entry_id}",
        timestamp(), scene, condition, "中", "低", timestamp(),
        source_scope="仅虚构测试情形",
    )


class FakeProvider:
    def __init__(self, query_vector=(1.0, 0.0), support=None, condition=None):
        self.query_vector = query_vector
        self.query_texts = []
        self.document_batches = []
        self.support_batches = []
        self.condition_batches = []
        self.condition = condition or (lambda _question, _condition: 0.1)
        self.support = support or (
            lambda _question, text: 0.9 if "安静" in text else 0.1
        )

    def embed_query(self, text: str):
        self.query_texts.append(text)
        return self.query_vector

    def embed_documents(self, texts):
        self.document_batches.append(list(texts))
        return [[1.0, 0.0] if "安静" in text else [0.0, 1.0] for text in texts]

    def score_support(self, question, documents):
        self.support_batches.append(list(documents))
        return [self.support(question, text) for text in documents]

    def score_condition_applicability(self, question, conditions):
        self.condition_batches.append(list(conditions))
        return [self.condition(question, condition) for condition in conditions]


class RetrievalWithEmbeddingsTests(unittest.TestCase):
    def test_semantic_match_can_recall_without_keyword_overlap(self):
        related = entry("P-1", "对声音敏感，入睡前希望保持安静")
        unrelated = entry("P-2", "周末喜欢整理书桌")
        provider = FakeProvider()

        results = search_entries(
            [unrelated, related], "夜里怕吵怎么办", vector_provider=provider,
        )

        self.assertEqual([item.id for item, _score in results], [related.id])
        self.assertEqual(provider.document_batches, [[
            "周末喜欢整理书桌", "对声音敏感，入睡前希望保持安静",
        ]])

    def test_applicability_gates_run_before_embedding(self):
        valid = entry("P-1", "对声音敏感，入睡前希望保持安静")
        wrong_scene = entry(
            "P-2", "对声音敏感，入睡前希望保持安静", scene="其他场景",
        )
        wrong_category = entry(
            "P-3", "对声音敏感，入睡前希望保持安静", category="价值观",
        )
        wrong_status = entry(
            "P-4", "对声音敏感，入睡前希望保持安静", status="尚未知晓",
        )
        wrong_condition = entry(
            "P-5", "对声音敏感，入睡前希望保持安静", condition="返校当天",
        )
        provider = FakeProvider()

        results = search_entries(
            [wrong_scene, wrong_category, wrong_status, wrong_condition, valid],
            "夜里怕吵怎么办", SCENE, category="偏好", status="用户确认",
            vector_provider=provider,
        )

        self.assertEqual([item.id for item, _score in results], [valid.id])
        self.assertEqual(provider.document_batches, [[valid.content]])

    def test_condition_gate_uses_semantic_judgment_for_unstated_conditions(self):
        matching = entry(
            "P-1", "对声音敏感，入睡前希望保持安静", condition="抽象条件甲",
        )
        unrelated = entry(
            "P-2", "周末喜欢整理书桌", condition="抽象条件乙",
        )
        provider = FakeProvider(
            condition=lambda _question, condition: 0.91
            if condition == "抽象条件甲" else 0.12,
        )

        results = search_entries(
            [unrelated, matching], "虚构问题是否成立", vector_provider=provider,
        )

        self.assertEqual([item.id for item, _score in results], [matching.id])
        self.assertEqual(
            provider.condition_batches,
            [["抽象条件乙", "抽象条件甲"]],
        )

    def test_explicit_active_condition_does_not_reinterpret_other_conditions(self):
        matching = entry(
            "P-1", "对声音敏感，入睡前希望保持安静", condition="抽象条件甲",
        )
        unrelated = entry(
            "P-2", "对声音敏感，入睡前希望保持安静", condition="抽象条件乙",
        )
        provider = FakeProvider(
            condition=lambda _question, _condition: 0.99,
        )

        results = search_entries(
            [unrelated, matching],
            "虚构问题",
            active_condition="抽象条件甲",
            vector_provider=provider,
        )

        self.assertEqual([item.id for item, _score in results], [matching.id])
        self.assertEqual(provider.condition_batches, [])

    def test_provider_failure_does_not_fall_back_to_keyword_ranking(self):
        matched = entry("P-1", "宿舍夜间关灯前希望提前商量")

        class BrokenProvider:
            def embed_query(self, _text):
                raise RuntimeError("synthetic model failure")

            def embed_documents(self, _texts):
                raise AssertionError("documents should not be encoded")

        with self.assertRaisesRegex(VectorRetrievalUnavailable, "向量编码失败"):
            search_entries(
                [matched], "宿舍关灯时间怎么商量", vector_provider=BrokenProvider(),
            )

    def test_fixed_alias_overlap_cannot_bypass_zero_semantic_similarity(self):
        candidate = entry("P-1", "使用耳机时也要注意音量")

        class OrthogonalProvider:
            def embed_query(self, _text):
                return [1.0, 0.0]

            def embed_documents(self, _texts):
                return [[0.0, 1.0]]

            def score_support(self, _question, documents):
                return [0.1 for _document in documents]

        results = search_entries(
            [candidate], "室友外放声音很大怎么办",
            vector_provider=OrthogonalProvider(),
        )

        self.assertEqual(results, [])

    def test_support_scores_control_order_instead_of_lexical_or_cosine_margins(self):
        lexical = entry("P-1", "耳机 外放 声音 关灯")
        semantic = entry("P-2", "夜间需要安静")

        class Provider:
            def embed_query(self, _text):
                return [1.0, 0.0]

            def embed_documents(self, _texts):
                return [
                    [0.60, math.sqrt(1 - 0.60 ** 2)],
                    [0.64, math.sqrt(1 - 0.64 ** 2)],
                ]

            def score_support(self, _question, documents):
                return [0.85 if "耳机" in text else 0.95 for text in documents]

        results = search_entries(
            [lexical, semantic], "外放 声音 耳机 关灯",
            vector_provider=Provider(),
        )

        self.assertEqual([item.id for item, _score in results], [semantic.id, lexical.id])
        self.assertGreater(results[0][1], results[1][1])

    def test_high_cosine_related_but_unsupported_evidence_is_rejected(self):
        sleep_schedule = entry("P-1", "平时十二点睡，早上七点起")
        overnight_boundary = entry("P-2", "没有确认过是否接受临时留宿")

        class Provider:
            def embed_query(self, _text):
                return [1.0, 0.0]

            def embed_documents(self, _texts):
                return [
                    [0.82, math.sqrt(1 - 0.82 ** 2)],
                    [0.61, math.sqrt(1 - 0.61 ** 2)],
                ]

            def score_support(self, question, documents):
                self_assertion = "留宿" in question
                return [
                    (0.95 if "留宿" in text else 0.2) if self_assertion
                    else 0.7
                    for text in documents
                ]

        results = search_entries(
            [sleep_schedule, overnight_boundary],
            "是否接受临时留宿？", vector_provider=Provider(),
        )

        self.assertEqual([item.id for item, _score in results], [overnight_boundary.id])
        self.assertGreater(results[0][1], 0.9)

    def test_low_cosine_supported_evidence_can_be_recalled(self):
        target = entry("P-1", "洗衣后会把地面水迹擦干")
        lexical_distractor = entry("P-2", "清洁轮值表")

        class Provider:
            def embed_query(self, _text):
                return [1.0, 0.0]

            def embed_documents(self, _texts):
                return [
                    [0.24, math.sqrt(1 - 0.24 ** 2)],
                    [0.86, math.sqrt(1 - 0.86 ** 2)],
                ]

            def score_support(self, _question, documents):
                return [0.93 if "水迹" in text else 0.18 for text in documents]

        results = search_entries(
            [target, lexical_distractor], "洗完衣服后地面湿了怎么办？",
            vector_provider=Provider(),
        )

        self.assertEqual([item.id for item, _score in results], [target.id])

    def test_support_reranker_can_keep_multiple_complementary_evidence_items(self):
        first = entry("P-1", "夜间需要安静")
        second = entry("P-2", "夜间看书只开局部小灯")
        far = entry("P-3", "喜欢白天拉开窗帘")

        class Provider:
            def embed_query(self, _text):
                return [1.0, 0.0]

            def embed_documents(self, _texts):
                return [
                    [0.76, math.sqrt(1 - 0.76 ** 2)],
                    [0.72, math.sqrt(1 - 0.72 ** 2)],
                    [0.60, math.sqrt(1 - 0.60 ** 2)],
                ]

            def score_support(self, _question, documents):
                return [
                    0.9 if "安静" in text
                    else 0.8 if "小灯" in text
                    else 0.1
                    for text in documents
                ]

        results = search_entries(
            [first, second, far], "夜里需要安静并减少灯光", vector_provider=Provider(),
        )

        self.assertEqual([item.id for item, _score in results], [first.id, second.id])

    def test_support_acceptance_does_not_depend_on_relative_margin(self):
        expected = entry("P-1", "对花粉过敏，不希望桌上长期摆鲜花")
        related = entry("P-2", "临时拿公共插排前会先在宿舍群里说明")

        class Provider:
            def embed_query(self, _text):
                return [1.0, 0.0]

            def embed_documents(self, _texts):
                return [[1.0, 0.0], [0.9, math.sqrt(1 - 0.9 ** 2)]]

            def score_support(self, _question, documents):
                return [0.99 if "鲜花" in text else 0.84 for text in documents]

        results = search_entries(
            [expected, related], "宿舍公共桌上可以一直摆放鲜花吗？",
            vector_provider=Provider(),
        )

        self.assertEqual(
            [item.id for item, _score in results], [expected.id, related.id],
        )

    def test_high_embedding_similarity_cannot_bypass_low_support(self):
        sport = entry("P-1", "周末通常去体育馆打羽毛球")

        class Provider:
            def embed_query(self, _text):
                return [1.0, 0.0]

            def embed_documents(self, _texts):
                return [[0.58, math.sqrt(1 - 0.58 ** 2)]]

            def score_support(self, _question, documents):
                return [0.04 for _document in documents]

        results = search_entries(
            [sport], "你平时喜欢什么运动？", vector_provider=Provider(),
        )

        self.assertEqual(results, [])

    def test_high_cosine_cannot_bypass_low_support(self):
        schedule = entry("P-1", "平时十二点睡觉")

        class Provider:
            def embed_query(self, _text):
                return [1.0, 0.0]

            def embed_documents(self, _texts):
                return [[0.9, math.sqrt(1 - 0.9 ** 2)]]

            def score_support(self, _question, documents):
                return [0.04 for _document in documents]

        results = search_entries(
            [schedule], "你什么时候睡觉？", vector_provider=Provider(),
        )

        self.assertEqual(results, [])

    def test_multi_facet_question_uses_one_complete_question_score(self):
        door = entry("P-1", "入睡后很怕反复开关门的声音")
        video = entry("P-2", "晚上十一点后不在宿舍视频通话")
        unrelated = entry("P-3", "周末喜欢打羽毛球")

        class FullQuestionProvider:
            def __init__(self):
                self.questions = []

            def embed_query(self, _text):
                return [1.0, 0.0]

            def embed_documents(self, _texts):
                return [[1.0, 0.0] for _text in _texts]

            def score_support(self, question, documents):
                self.questions.append(question)
                return [
                    0.94 if "开关门" in document
                    else 0.91 if "视频" in document
                    else 0.03
                    for document in documents
                ]

        provider = FullQuestionProvider()
        results = search_entries(
            [door, video, unrelated],
            "夜里既要减少开关门的声音，又不想听见室友视频聊天，应该怎么协调？",
            vector_provider=provider,
        )

        self.assertEqual([item.id for item, _score in results], [door.id, video.id])
        self.assertEqual(
            provider.questions,
            ["夜里既要减少开关门的声音，又不想听见室友视频聊天，应该怎么协调？"],
        )

    def test_keyword_mode_is_explicit_and_independent(self):
        matched = entry("P-1", "宿舍夜间关灯前希望提前商量")

        results = search_entries(
            [matched], "宿舍关灯时间怎么商量", retrieval_mode="keyword",
        )

        self.assertEqual([item.id for item, _score in results], [matched.id])

    def test_invalid_vector_dimension_is_an_explicit_failure(self):
        candidate = entry("P-1", "夜间需要安静")

        class WrongDimensionProvider:
            def embed_query(self, _text):
                return [1.0, 0.0]

            def embed_documents(self, _texts):
                return [[1.0]]

            def score_support(self, _question, documents):
                return [0.9 for _document in documents]

        with self.assertRaisesRegex(VectorRetrievalUnavailable, "维度不一致"):
            search_entries(
                [candidate], "夜里怕吵怎么办",
                vector_provider=WrongDimensionProvider(),
            )

    def test_stage_c_preflight_does_not_hide_vector_failure(self):
        candidate = entry("P-1", "夜间需要安静")

        class BrokenProvider:
            def embed_query(self, _text):
                raise RuntimeError("synthetic inference failure")

            def embed_documents(self, _texts):
                raise AssertionError("query encoding should fail first")

        class Store:
            def __init__(self, entries):
                self.entries = entries

            def list_entries(self):
                return list(self.entries)

        stores = {"甲": Store([]), "乙": Store([candidate])}
        with self.assertRaisesRegex(VectorRetrievalUnavailable, "向量编码失败"):
            stage_c_pair_preflight(
                stores, "夜里宿舍声音怎么协调？",
                embedding_provider=BrokenProvider(),
            )

    def test_flat_weak_semantic_scores_do_not_create_unrelated_evidence(self):
        first = entry("P-1", "周末喜欢整理书桌")
        second = entry("P-2", "偶尔给绿植浇水")

        class FlatProvider:
            def embed_query(self, _text):
                return [1.0, 0.0]

            def embed_documents(self, texts):
                return [[0.5, 0.8660254] for _text in texts]

            def score_support(self, _question, documents):
                return [0.12 for _document in documents]

        results = search_entries(
            [first, second], "夜里怕吵怎么办", vector_provider=FlatProvider(),
        )

        self.assertEqual(results, [])

    def test_single_weak_semantic_candidate_is_not_enough(self):
        only = entry("P-1", "偶尔给绿植浇水")

        class WeakProvider:
            def embed_query(self, _text):
                return [1.0, 0.0]

            def embed_documents(self, _texts):
                return [[0.5, 0.8660254]]

            def score_support(self, _question, documents):
                return [0.05 for _document in documents]

        results = search_entries(
            [only], "夜里怕吵怎么办", vector_provider=WeakProvider(),
        )

        self.assertEqual(results, [])

    def test_support_reranker_failure_is_explicit(self):
        candidate = entry("P-1", "夜间需要安静")

        class BrokenReranker:
            def embed_query(self, _text):
                return [1.0, 0.0]

            def embed_documents(self, _texts):
                return [[1.0, 0.0]]

            def score_support(self, _question, _documents):
                raise RuntimeError("synthetic reranker failure")

        with self.assertRaisesRegex(VectorRetrievalUnavailable, "支持性重排失败"):
            search_entries(
                [candidate], "夜里怕吵怎么办",
                vector_provider=BrokenReranker(),
            )

    def test_vector_mode_without_support_reranker_does_not_accept_cosine(self):
        candidate = entry("P-1", "夜间需要安静")

        class EmbeddingOnlyProvider:
            def embed_query(self, _text):
                return [1.0, 0.0]

            def embed_documents(self, _texts):
                return [[1.0, 0.0]]

        with self.assertRaisesRegex(VectorRetrievalUnavailable, "缺少支持性重排"):
            search_entries(
                [candidate], "夜里怕吵怎么办",
                vector_provider=EmbeddingOnlyProvider(),
            )


class LocalEmbeddingProviderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.model_dir = Path(self.temp.name)
        for name in (
            "config.json", "model.safetensors", "tokenizer.json",
            "tokenizer_config.json", "vocab.json", "merges.txt",
        ):
            (self.model_dir / name).write_bytes(b"")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_missing_files_are_reported_without_loading_a_model(self):
        (self.model_dir / "model.safetensors").unlink()
        self.assertEqual(missing_model_files(self.model_dir), ["model.safetensors"])

    def test_left_padded_rows_pool_the_last_real_token(self):
        attention_mask = [
            [0, 0, 0, 1, 1, 1],
            [0, 0, 1, 1, 1, 1],
            [1, 1, 1, 1, 1, 1],
        ]
        hidden_states = [
            [10, 11, 12, 13, 14, 15],
            [20, 21, 22, 23, 24, 25],
            [30, 31, 32, 33, 34, 35],
        ]

        positions = _last_non_padding_indices(attention_mask)
        pooled = [row[position] for row, position in zip(hidden_states, positions)]

        self.assertEqual(positions, [5, 5, 5])
        self.assertEqual(pooled, [15, 25, 35])

    def test_document_and_query_vectors_are_cached_and_deduplicated(self):
        encoded = []

        def encoder(texts):
            encoded.extend(texts)
            return [[1.0, 0.0] for _text in texts]

        provider = LocalEmbeddingProvider(self.model_dir, batch_encoder=encoder)
        first = provider.embed_documents(["相同文本", "相同文本"])
        provider.embed_documents(["相同文本"])
        provider.embed_query("同一问题")
        provider.embed_query("同一问题")

        self.assertEqual(len(first), 2)
        self.assertEqual(encoded[:1], ["相同文本"])
        self.assertEqual(encoded[1], f"Instruct: {QUERY_INSTRUCTION}\nQuery:同一问题")
        self.assertEqual(len(encoded), 2)

    def test_query_instruction_is_part_of_the_query_cache_key(self):
        encoded = []

        def encoder(texts):
            encoded.extend(texts)
            return [[1.0, 0.0] for _text in texts]

        provider = LocalEmbeddingProvider(self.model_dir, batch_encoder=encoder)
        provider.embed_query("同一问题")
        provider.query_instruction = "Retrieve profile evidence for the question"
        provider.embed_query("同一问题")

        self.assertEqual(len(encoded), 2)
        self.assertEqual(
            encoded[1],
            "Instruct: Retrieve profile evidence for the question\nQuery:同一问题",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
