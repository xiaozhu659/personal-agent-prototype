"""Offline Qwen3 support reranker and combined local evidence provider."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Sequence
import math
import os
from pathlib import Path
import threading

from local_embedding import (
    LocalEmbeddingProvider, LocalEmbeddingUnavailable, MODEL_NAME as EMBEDDING_MODEL_NAME,
    default_model_dir as default_embedding_model_dir, load_local_embedding_provider,
    missing_model_files as missing_embedding_files,
)


MODEL_NAME = "Qwen3-Reranker-0.6B"
MODEL_REPOSITORY = "Qwen/Qwen3-Reranker-0.6B"
MODEL_REVISION = "master"
DEFAULT_MAX_LENGTH = 1024
DEFAULT_BATCH_SIZE = 2
DEFAULT_CACHE_SIZE = 2048
SUPPORT_INSTRUCTION = (
    "Decide whether the Document can be used as evidence when answering the "
    "Query. It counts when it supplies at least one relevant choice, preference, "
    "boundary, action, time, quantity, reason, condition, or personal habit, "
    "even if the whole Query is not answered. Judge the ordinary meaning rather "
    "than lexical overlap."
)
CONDITION_APPLICABILITY_INSTRUCTION = (
    "Decide whether the Query clearly establishes or entails the Condition. "
    "The Condition counts only when the Query states it, explicitly implies it, "
    "or provides a matching concrete occasion. A related topic, a possible "
    "future situation, an unspecified occasion, or a negated condition does not "
    "count. Judge the ordinary meaning rather than lexical overlap."
)
CLAIM_SUPPORT_INSTRUCTION = (
    "Decide whether the Document supports every material element of the Claim. "
    "Material elements include the subject, positive or negative polarity, action "
    "or preference, object, time, frequency, condition, completion status, and "
    "order. Topical overlap, a shared entity, or a related action alone is not "
    "enough. A paraphrase is acceptable only when it preserves all material "
    "elements and adds no fact, scope change, completed action, or commitment."
)
SYSTEM_PREFIX = (
    "<|im_start|>system\n"
    "Judge whether the Document meets the requirements based on the Query and the "
    "Instruct provided. Note that the answer can only be \"yes\" or \"no\"."
    "<|im_end|>\n<|im_start|>user\n"
)
ASSISTANT_SUFFIX = (
    "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
)
REQUIRED_MODEL_FILES = (
    "config.json",
    "model.safetensors",
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.json",
    "merges.txt",
)


class LocalRerankerUnavailable(RuntimeError):
    """The local reranker or its runtime dependencies are unavailable."""


class LocalRetrievalUnavailable(RuntimeError):
    """The complete local embedding and support-reranking chain is unavailable."""


def default_model_dir() -> Path:
    configured = os.environ.get("DORM_AGENT_RERANKER_MODEL", "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return base / "DormAgent" / "models" / MODEL_NAME


def missing_model_files(model_dir: Path) -> list[str]:
    if not model_dir.is_dir():
        return list(REQUIRED_MODEL_FILES)
    return [name for name in REQUIRED_MODEL_FILES if not (model_dir / name).is_file()]


def format_pair(
    question: str, document: str, instruction: str = SUPPORT_INSTRUCTION,
) -> str:
    instruction = instruction.strip()
    question = question.strip()
    document = document.strip()
    if not instruction or not question or not document:
        raise ValueError("reranker instruction, question, and document must not be empty")
    return (
        f"<Instruct>: {instruction}\n"
        f"<Query>: {question}\n"
        f"<Document>: {document}"
    )


def _single_token_id(tokenizer, token: str) -> int:
    token_ids = tokenizer.encode(token, add_special_tokens=False)
    if len(token_ids) != 1:
        raise LocalRerankerUnavailable(
            f"本地重排模型的 {token!r} 标记不是单一 token"
        )
    return int(token_ids[0])


class LocalRerankerProvider:
    """Lazy CPU-only binary support scorer with a bounded in-memory LRU cache."""

    def __init__(
        self,
        model_dir: str | Path | None = None,
        *,
        max_length: int = DEFAULT_MAX_LENGTH,
        batch_size: int = DEFAULT_BATCH_SIZE,
        cache_size: int = DEFAULT_CACHE_SIZE,
        text_scorer: Callable[[Sequence[str]], Sequence[float]] | None = None,
        instruction: str = SUPPORT_INSTRUCTION,
    ):
        self.model_dir = Path(model_dir or default_model_dir()).expanduser().resolve()
        missing = missing_model_files(self.model_dir)
        if missing:
            raise LocalRerankerUnavailable(
                f"本地模型文件不完整：{self.model_dir}，缺少 {', '.join(missing)}"
            )
        if max_length <= 0 or batch_size <= 0 or cache_size <= 0:
            raise ValueError("reranker limits must be positive")
        if not isinstance(instruction, str) or not instruction.strip():
            raise ValueError("reranker instruction must not be empty")
        self.max_length = max_length
        self.batch_size = batch_size
        self.cache_size = cache_size
        self.instruction = instruction.strip()
        self._text_scorer = text_scorer
        self._tokenizer = None
        self._model = None
        self._torch = None
        self._prefix_tokens: tuple[int, ...] = ()
        self._suffix_tokens: tuple[int, ...] = ()
        self._true_token_id = -1
        self._false_token_id = -1
        self._cache: OrderedDict[tuple[str, str, str], float] = OrderedDict()
        self._load_lock = threading.Lock()
        self._cache_lock = threading.Lock()

    def _load(self) -> None:
        if self._text_scorer is not None or self._model is not None:
            return
        with self._load_lock:
            if self._model is not None:
                return
            try:
                import torch
                from transformers import AutoModelForCausalLM, AutoTokenizer
            except ImportError as error:
                raise LocalRerankerUnavailable(
                    "缺少本地重排依赖；请安装 requirements-embedding.txt"
                ) from error
            try:
                tokenizer = AutoTokenizer.from_pretrained(
                    str(self.model_dir), padding_side="left", local_files_only=True,
                )
                model = AutoModelForCausalLM.from_pretrained(
                    str(self.model_dir), dtype=torch.float32, local_files_only=True,
                )
                model.eval()
                prefix_tokens = tuple(tokenizer.encode(
                    SYSTEM_PREFIX, add_special_tokens=False,
                ))
                suffix_tokens = tuple(tokenizer.encode(
                    ASSISTANT_SUFFIX, add_special_tokens=False,
                ))
                true_token_id = _single_token_id(tokenizer, "yes")
                false_token_id = _single_token_id(tokenizer, "no")
            except LocalRerankerUnavailable:
                raise
            except Exception as error:
                raise LocalRerankerUnavailable(
                    f"无法从本地目录加载 {MODEL_NAME}"
                ) from error
            self._torch = torch
            self._tokenizer = tokenizer
            self._model = model
            self._prefix_tokens = prefix_tokens
            self._suffix_tokens = suffix_tokens
            self._true_token_id = true_token_id
            self._false_token_id = false_token_id

    def _score_with_transformers(self, texts: Sequence[str]) -> list[float]:
        self._load()
        torch = self._torch
        tokenizer = self._tokenizer
        model = self._model
        if torch is None or tokenizer is None or model is None:
            raise LocalRerankerUnavailable("本地重排模型尚未加载")

        scores: list[float] = []
        content_limit = self.max_length - len(self._prefix_tokens) - len(self._suffix_tokens)
        if content_limit <= 0:
            raise LocalRerankerUnavailable("本地重排模型的最大长度过小")
        try:
            with torch.inference_mode():
                for start in range(0, len(texts), self.batch_size):
                    batch = list(texts[start:start + self.batch_size])
                    encoded = tokenizer(
                        batch, padding=False, truncation="longest_first",
                        return_attention_mask=False, max_length=content_limit,
                    )
                    rows = [
                        list(self._prefix_tokens) + list(row) + list(self._suffix_tokens)
                        for row in encoded["input_ids"]
                    ]
                    inputs = tokenizer.pad(
                        {"input_ids": rows}, padding=True,
                        return_tensors="pt",
                    )
                    outputs = model(**inputs)
                    final_logits = outputs.logits[:, -1, :]
                    yes_no = torch.stack((
                        final_logits[:, self._false_token_id],
                        final_logits[:, self._true_token_id],
                    ), dim=1)
                    batch_scores = torch.softmax(yes_no, dim=1)[:, 1]
                    scores.extend(float(value) for value in batch_scores.cpu().tolist())
        except LocalRerankerUnavailable:
            raise
        except Exception as error:
            raise LocalRerankerUnavailable("本地支持性重排推理失败") from error
        return scores

    def _score_support(
        self, question: str, documents: Sequence[str], instruction: str,
    ) -> Sequence[float]:
        if not documents:
            return []
        instruction = instruction.strip()
        keys = [
            (question.strip(), document.strip(), instruction)
            for document in documents
        ]
        if any(not query or not document or not instruction for query, document, instruction in keys):
            raise LocalRerankerUnavailable("支持性重排的查询或文档为空")

        with self._cache_lock:
            for key in keys:
                if key in self._cache:
                    self._cache.move_to_end(key)

        pending: OrderedDict[tuple[str, str, str], str] = OrderedDict()
        for key in keys:
            if key not in self._cache and key not in pending:
                pending[key] = format_pair(key[0], key[1], instruction)
        if pending:
            pending_keys = list(pending)
            texts = list(pending.values())
            scorer = self._text_scorer or self._score_with_transformers
            try:
                raw_scores = list(scorer(texts))
            except LocalRerankerUnavailable:
                raise
            except Exception as error:
                raise LocalRerankerUnavailable("本地支持性重排推理失败") from error
            if len(raw_scores) != len(texts):
                raise LocalRerankerUnavailable("本地重排返回的分数数量不正确")
            validated_scores = []
            for raw_score in raw_scores:
                try:
                    score = float(raw_score)
                except (TypeError, ValueError) as error:
                    raise LocalRerankerUnavailable(
                        "本地重排分数包含非数值"
                    ) from error
                if not math.isfinite(score) or not 0.0 <= score <= 1.0:
                    raise LocalRerankerUnavailable(
                        "本地重排分数不在 0 到 1 之间"
                    )
                validated_scores.append(score)
            with self._cache_lock:
                for key, score in zip(pending_keys, validated_scores):
                    self._cache[key] = score
                    self._cache.move_to_end(key)
                while len(self._cache) > self.cache_size:
                    self._cache.popitem(last=False)

        with self._cache_lock:
            return [self._cache[key] for key in keys]

    def score_support(
        self, question: str, documents: Sequence[str],
    ) -> Sequence[float]:
        return self._score_support(question, documents, self.instruction)

    def score_condition_applicability(
        self, question: str, conditions: Sequence[str],
    ) -> Sequence[float]:
        return self._score_support(
            question,
            conditions,
            CONDITION_APPLICABILITY_INSTRUCTION,
        )

    def score_claim_support(
        self, claim: str, documents: Sequence[str],
    ) -> Sequence[float]:
        return self._score_support(claim, documents, CLAIM_SUPPORT_INSTRUCTION)


class LocalRetrievalProvider:
    """Combined embedding recall and binary support reranking."""

    def __init__(
        self, embedding_provider: LocalEmbeddingProvider,
        reranker_provider: LocalRerankerProvider,
    ):
        self.embedding_provider = embedding_provider
        self.reranker_provider = reranker_provider

    @property
    def query_instruction(self) -> str:
        return self.embedding_provider.query_instruction

    @query_instruction.setter
    def query_instruction(self, value: str) -> None:
        self.embedding_provider.query_instruction = value

    def embed_query(self, text: str):
        return self.embedding_provider.embed_query(text)

    def embed_documents(self, texts: Sequence[str]):
        return self.embedding_provider.embed_documents(texts)

    def score_support(
        self, question: str, documents: Sequence[str],
    ) -> Sequence[float]:
        return self.reranker_provider.score_support(question, documents)

    def score_condition_applicability(
        self, question: str, conditions: Sequence[str],
    ) -> Sequence[float]:
        return self.reranker_provider.score_condition_applicability(
            question,
            conditions,
        )

    def score_claim_support(
        self, claim: str, documents: Sequence[str],
    ) -> Sequence[float]:
        return self.reranker_provider.score_claim_support(claim, documents)


def load_local_retrieval_provider(
    embedding_model_dir: str | Path | None = None,
    reranker_model_dir: str | Path | None = None,
) -> LocalRetrievalProvider:
    try:
        embeddings = load_local_embedding_provider(embedding_model_dir)
    except LocalEmbeddingUnavailable as error:
        raise LocalRetrievalUnavailable(
            f"{EMBEDDING_MODEL_NAME} 不可用：{error}"
        ) from error
    try:
        reranker = LocalRerankerProvider(reranker_model_dir)
        reranker._load()
    except LocalRerankerUnavailable as error:
        raise LocalRetrievalUnavailable(
            f"{MODEL_NAME} 不可用：{error}"
        ) from error
    return LocalRetrievalProvider(embeddings, reranker)


def try_load_local_retrieval_provider(
    embedding_model_dir: str | Path | None = None,
    reranker_model_dir: str | Path | None = None,
) -> tuple[LocalRetrievalProvider | None, str]:
    if os.environ.get("DORM_AGENT_DISABLE_LOCAL_RETRIEVAL", "").strip() == "1":
        return None, "本地画像检索已由环境变量关闭"
    embedding_path = Path(
        embedding_model_dir or default_embedding_model_dir()
    ).expanduser().resolve()
    reranker_path = Path(
        reranker_model_dir or default_model_dir()
    ).expanduser().resolve()
    missing = [
        *[f"嵌入模型缺少 {name}" for name in missing_embedding_files(embedding_path)],
        *[f"重排模型缺少 {name}" for name in missing_model_files(reranker_path)],
    ]
    if missing:
        return None, f"本地画像检索不可用：{', '.join(missing)}"
    try:
        provider = load_local_retrieval_provider(embedding_path, reranker_path)
        return provider, f"{EMBEDDING_MODEL_NAME} + {MODEL_NAME} 本地支持性检索"
    except LocalRetrievalUnavailable as error:
        return None, f"本地画像检索不可用：{error}"
