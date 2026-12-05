"""Offline Qwen3 embedding provider for local profile retrieval."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Sequence
import os
from pathlib import Path
import threading


MODEL_NAME = "Qwen3-Embedding-0.6B"
MODEL_REPOSITORY = "Qwen/Qwen3-Embedding-0.6B"
MODEL_REVISION = "master"
DEFAULT_MAX_LENGTH = 512
DEFAULT_CACHE_SIZE = 2048
QUERY_INSTRUCTION = (
    "Given a web search query, retrieve relevant passages that answer the query"
)
REQUIRED_MODEL_FILES = (
    "config.json",
    "model.safetensors",
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.json",
    "merges.txt",
)


class LocalEmbeddingUnavailable(RuntimeError):
    """The local model or its runtime dependencies are unavailable."""


def default_model_dir() -> Path:
    configured = os.environ.get("DORM_AGENT_EMBEDDING_MODEL", "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return base / "DormAgent" / "models" / MODEL_NAME


def missing_model_files(model_dir: Path) -> list[str]:
    if not model_dir.is_dir():
        return list(REQUIRED_MODEL_FILES)
    return [name for name in REQUIRED_MODEL_FILES if not (model_dir / name).is_file()]


def format_query(text: str, instruction: str = QUERY_INSTRUCTION) -> str:
    instruction = instruction.strip()
    if not instruction:
        raise ValueError("query instruction must not be empty")
    return f"Instruct: {instruction}\nQuery:{text.strip()}"


def _last_non_padding_indices(attention_mask: Sequence[Sequence[int]]) -> list[int]:
    """Return each row's final real-token position, including with left padding."""
    positions = []
    for row in attention_mask:
        valid_positions = [index for index, value in enumerate(row) if value]
        if not valid_positions:
            raise ValueError("attention mask must contain at least one active token")
        positions.append(valid_positions[-1])
    return positions


class LocalEmbeddingProvider:
    """Lazy CPU-only embedding provider with a bounded in-memory LRU cache."""

    def __init__(
        self,
        model_dir: str | Path | None = None,
        *,
        max_length: int = DEFAULT_MAX_LENGTH,
        cache_size: int = DEFAULT_CACHE_SIZE,
        batch_encoder: Callable[[Sequence[str]], Sequence[Sequence[float]]] | None = None,
        query_instruction: str = QUERY_INSTRUCTION,
    ):
        self.model_dir = Path(model_dir or default_model_dir()).expanduser().resolve()
        missing = missing_model_files(self.model_dir)
        if missing:
            raise LocalEmbeddingUnavailable(
                f"本地模型文件不完整：{self.model_dir}，缺少 {', '.join(missing)}"
            )
        if max_length <= 0 or cache_size <= 0:
            raise ValueError("embedding limits must be positive")
        if not isinstance(query_instruction, str) or not query_instruction.strip():
            raise ValueError("query instruction must not be empty")
        self.max_length = max_length
        self.cache_size = cache_size
        self.query_instruction = query_instruction.strip()
        self._batch_encoder = batch_encoder
        self._tokenizer = None
        self._model = None
        self._torch = None
        self._cache: OrderedDict[str, tuple[float, ...]] = OrderedDict()
        self._load_lock = threading.Lock()
        self._cache_lock = threading.Lock()

    def _load(self) -> None:
        if self._batch_encoder is not None or self._model is not None:
            return
        with self._load_lock:
            if self._model is not None:
                return
            try:
                import torch
                from transformers import AutoModel, AutoTokenizer
            except ImportError as error:
                raise LocalEmbeddingUnavailable(
                    "缺少本地嵌入依赖；请安装 requirements-embedding.txt"
                ) from error
            try:
                tokenizer = AutoTokenizer.from_pretrained(
                    str(self.model_dir), padding_side="left", local_files_only=True,
                )
                model = AutoModel.from_pretrained(
                    str(self.model_dir), local_files_only=True,
                )
                model.eval()
            except Exception as error:
                raise LocalEmbeddingUnavailable(
                    f"无法从本地目录加载 {MODEL_NAME}"
                ) from error
            self._torch = torch
            self._tokenizer = tokenizer
            self._model = model

    def _encode_with_transformers(
        self, texts: Sequence[str],
    ) -> list[tuple[float, ...]]:
        self._load()
        torch = self._torch
        tokenizer = self._tokenizer
        model = self._model
        if torch is None or tokenizer is None or model is None:
            raise LocalEmbeddingUnavailable("本地嵌入模型尚未加载")
        batches: list[tuple[float, ...]] = []
        try:
            with torch.inference_mode():
                for start in range(0, len(texts), 8):
                    batch = list(texts[start:start + 8])
                    encoded = tokenizer(
                        batch, padding=True, truncation=True,
                        max_length=self.max_length, return_tensors="pt",
                    )
                    outputs = model(**encoded)
                    hidden = outputs.last_hidden_state
                    attention = encoded["attention_mask"]
                    sequence_lengths = torch.tensor(
                        _last_non_padding_indices(attention.tolist()),
                        device=hidden.device,
                    )
                    pooled = hidden[
                        torch.arange(hidden.shape[0]), sequence_lengths
                    ]
                    normalized = torch.nn.functional.normalize(pooled, p=2, dim=1)
                    batches.extend(
                        tuple(float(value) for value in row)
                        for row in normalized.detach().cpu().tolist()
                    )
        except Exception as error:
            raise LocalEmbeddingUnavailable("本地嵌入推理失败") from error
        return batches

    def _encode_cached(self, texts: Sequence[str], *, as_query: bool) -> list[Sequence[float]]:
        keys = [
            ("query:" if as_query else "document:")
            + (format_query(text, self.query_instruction) if as_query else text)
            for text in texts
        ]
        with self._cache_lock:
            for key in keys:
                if key in self._cache:
                    self._cache.move_to_end(key)

        pending: OrderedDict[str, str] = OrderedDict()
        for index, key in enumerate(keys):
            if key not in self._cache and key not in pending:
                pending[key] = texts[index]
        if pending:
            pending_keys = list(pending)
            missing_texts = list(pending.values())
            if as_query:
                missing_texts = [
                    format_query(text, self.query_instruction) for text in missing_texts
                ]
            encoder = self._batch_encoder or self._encode_with_transformers
            try:
                vectors = list(encoder(missing_texts))
            except LocalEmbeddingUnavailable:
                raise
            except Exception as error:
                raise LocalEmbeddingUnavailable("本地嵌入推理失败") from error
            if len(vectors) != len(missing_texts):
                raise LocalEmbeddingUnavailable("本地嵌入返回的向量数量不正确")
            with self._cache_lock:
                for key, vector in zip(pending_keys, vectors):
                    self._cache[key] = tuple(float(value) for value in vector)
                    self._cache.move_to_end(key)
                while len(self._cache) > self.cache_size:
                    self._cache.popitem(last=False)

        with self._cache_lock:
            return [self._cache[key] for key in keys]

    def embed_query(self, text: str) -> Sequence[float]:
        return self._encode_cached([text], as_query=True)[0]

    def embed_documents(self, texts: Sequence[str]) -> Sequence[Sequence[float]]:
        return self._encode_cached(texts, as_query=False)


def load_local_embedding_provider(
    model_dir: str | Path | None = None,
) -> LocalEmbeddingProvider:
    provider = LocalEmbeddingProvider(model_dir)
    provider._load()
    return provider


def try_load_local_embedding_provider(
    model_dir: str | Path | None = None,
) -> tuple[LocalEmbeddingProvider | None, str]:
    if os.environ.get("DORM_AGENT_DISABLE_LOCAL_EMBEDDINGS", "").strip() == "1":
        return None, "向量检索不可用：本地嵌入已由环境变量关闭；使用独立关键词检索"
    path = Path(model_dir or default_model_dir()).expanduser().resolve()
    missing = missing_model_files(path)
    if missing:
        return None, f"向量检索不可用：本地模型未安装；使用独立关键词检索（{path}）"
    try:
        return load_local_embedding_provider(path), f"{MODEL_NAME} 本地向量检索"
    except LocalEmbeddingUnavailable as error:
        return None, f"向量检索不可用：{error}；使用独立关键词检索"
