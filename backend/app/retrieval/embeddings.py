"""Model-independent embedding provider abstraction.

Verified provider support:
- **Gemini** (`generativelanguage.googleapis.com/v1beta`): supports native embeddings via
  `models/{model}:embedContent` and `:batchEmbedContents` with `outputDimensionality`.
  For `gemini-embedding-001` with reduced dimensions (e.g. 768), vectors are L2-normalized
  locally for cosine similarity.
- **Groq**: does NOT offer a native embeddings API endpoint and is intentionally NOT
  configured as an embedding provider.
- **DeterministicHashEmbeddingProvider**: offline, zero-network fake embedding provider for
  unit tests, deterministic evaluation harnesses, and credential-free local runs.
"""

from __future__ import annotations

import asyncio
import hashlib
import math
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx

from app.core.config import Settings
from app.retrieval.errors import RetrievalError
from app.retrieval.lexical import extract_technical_tokens


def l2_normalize(vector: list[float]) -> list[float]:
    if not vector:
        raise RetrievalError("invalid_embedding", "Embedding vector must not be empty.", 502)
    norm_sq = 0.0
    for val in vector:
        if not math.isfinite(val):
            raise RetrievalError(
                "invalid_embedding", "Embedding vector contains non-finite value.", 502
            )
        norm_sq += val * val
    norm = math.sqrt(norm_sq)
    if norm == 0.0:
        return [0.0 for _ in vector]
    return [val / norm for val in vector]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        raise RetrievalError(
            "embedding_dimension_mismatch",
            f"Vector dimension mismatch: {len(a)} != {len(b)}.",
            422,
        )
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))


@dataclass(slots=True)
class EmbeddingResult:
    vectors: list[list[float]]
    provider: str
    model: str
    dimensions: int
    total_tokens_estimated: int
    attempts: int = 1


class EmbeddingProvider(ABC):
    provider_name: str
    model: str
    dimensions: int

    @abstractmethod
    async def embed_text(self, text: str) -> list[float]:
        """Embed a single text string."""

    @abstractmethod
    async def embed_batch(self, texts: list[str]) -> EmbeddingResult:
        """Embed a bounded batch of text strings."""


class DeterministicHashEmbeddingProvider(EmbeddingProvider):
    """Offline deterministic feature-hashing embedding provider.

    Encodes technical tokens and character 3-grams into a fixed-dimension
    L2-normalized vector. Useful for tests and offline evaluation without
    external API calls. It is NOT a neural semantic model.
    """

    def __init__(self, *, dimensions: int = 768, model: str = "hash-ngram-v1") -> None:
        if dimensions < 8 or dimensions > 4096:
            raise ValueError("dimensions must be between 8 and 4096")
        self.provider_name = "hash"
        self.model = model
        self.dimensions = dimensions

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dimensions
        if not text or not text.strip():
            return vec
        tokens = extract_technical_tokens(text, include_stopwords=False)
        for token in tokens:
            h = int.from_bytes(
                hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest(), "big"
            )
            idx = h % self.dimensions
            sign = 1.0 if ((h >> 1) & 1) == 0 else -1.0
            vec[idx] += sign * 2.0
            # Character 3-grams help partial identifier / morphology overlap.
            if len(token) >= 3:
                for i in range(len(token) - 2):
                    gram = token[i : i + 3]
                    gh = int.from_bytes(
                        hashlib.blake2b(gram.encode("utf-8"), digest_size=8).digest(), "big"
                    )
                    gidx = gh % self.dimensions
                    gsign = 1.0 if ((gh >> 1) & 1) == 0 else -1.0
                    vec[gidx] += gsign * 0.4
        return l2_normalize(vec)

    def embed_batch_sync(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]

    async def embed_text(self, text: str) -> list[float]:
        return self._embed_one(text)

    async def embed_batch(self, texts: list[str]) -> EmbeddingResult:
        if not texts:
            return EmbeddingResult(
                vectors=[],
                provider=self.provider_name,
                model=self.model,
                dimensions=self.dimensions,
                total_tokens_estimated=0,
            )
        vectors = self.embed_batch_sync(texts)
        est_tokens = sum(max(1, len(t) // 4) for t in texts)
        return EmbeddingResult(
            vectors=vectors,
            provider=self.provider_name,
            model=self.model,
            dimensions=self.dimensions,
            total_tokens_estimated=est_tokens,
        )


class GeminiEmbeddingProvider(EmbeddingProvider):
    """Gemini v1beta REST embedding provider (embedContent / batchEmbedContents)."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gemini-embedding-001",
        dimensions: int = 768,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.25,
        max_batch_size: int = 64,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise RetrievalError(
                "embedding_provider_not_configured",
                "GEMINI_API_KEY is required for the Gemini embedding provider.",
                503,
            )
        self.provider_name = "gemini"
        self.model = model
        self.dimensions = dimensions
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds
        self.max_batch_size = max(1, min(100, max_batch_size))
        self.transport = transport
        self.sleep = sleep or asyncio.sleep

    def _validate_vector(self, raw: object) -> list[float]:
        if not isinstance(raw, list) or not raw:
            raise RetrievalError(
                "invalid_embedding_response",
                "Embedding provider returned an empty or malformed vector.",
                502,
            )
        try:
            vec = [float(v) for v in raw]
        except (TypeError, ValueError) as exc:
            raise RetrievalError(
                "invalid_embedding_response",
                "Embedding vector contained non-numeric values.",
                502,
            ) from exc
        if len(vec) != self.dimensions:
            raise RetrievalError(
                "embedding_dimension_mismatch",
                f"Expected {self.dimensions} embedding dimensions, received {len(vec)}.",
                502,
            )
        return l2_normalize(vec)

    async def _post_json(self, url: str, payload: dict) -> tuple[dict, int]:
        attempts = 0
        last_err: RetrievalError | None = None
        async with httpx.AsyncClient(
            timeout=self.timeout_seconds, transport=self.transport
        ) as client:
            for attempt in range(self.max_retries + 1):
                attempts = attempt + 1
                try:
                    resp = await client.post(
                        url,
                        params={"key": self.api_key},
                        json=payload,
                    )
                except httpx.TimeoutException as exc:
                    last_err = RetrievalError(
                        "embedding_provider_timeout",
                        "Embedding provider request timed out.",
                        504,
                    )
                    if attempt < self.max_retries:
                        await self.sleep(self.retry_backoff_seconds * (2**attempt))
                        continue
                    raise last_err from exc
                except httpx.HTTPError as exc:
                    last_err = RetrievalError(
                        "embedding_provider_unavailable",
                        "Embedding provider request failed.",
                        503,
                    )
                    if attempt < self.max_retries:
                        await self.sleep(self.retry_backoff_seconds * (2**attempt))
                        continue
                    raise last_err from exc

                if resp.status_code == 429:
                    last_err = RetrievalError(
                        "embedding_rate_limited",
                        "Embedding provider rate limit exceeded.",
                        503,
                    )
                    if attempt < self.max_retries:
                        await self.sleep(self.retry_backoff_seconds * (2**attempt))
                        continue
                    raise last_err
                if resp.status_code >= 500:
                    last_err = RetrievalError(
                        "embedding_provider_unavailable",
                        "Embedding provider returned a server error.",
                        503,
                    )
                    if attempt < self.max_retries:
                        await self.sleep(self.retry_backoff_seconds * (2**attempt))
                        continue
                    raise last_err
                if resp.status_code >= 400:
                    raise RetrievalError(
                        "embedding_bad_request",
                        "Embedding provider rejected the request.",
                        422,
                    )
                try:
                    data = resp.json()
                except ValueError as exc:
                    raise RetrievalError(
                        "invalid_embedding_response",
                        "Embedding provider returned invalid JSON.",
                        502,
                    ) from exc
                if not isinstance(data, dict):
                    raise RetrievalError(
                        "invalid_embedding_response",
                        "Embedding provider response must be a JSON object.",
                        502,
                    )
                return data, attempts
        raise last_err or RetrievalError(
            "embedding_provider_unavailable", "Embedding request failed.", 503
        )

    async def embed_text(self, text: str) -> list[float]:
        url = f"{self.base_url}/models/{self.model}:embedContent"
        payload = {
            "model": f"models/{self.model}",
            "content": {"parts": [{"text": text}]},
            "outputDimensionality": self.dimensions,
        }
        data, _attempts = await self._post_json(url, payload)
        emb = data.get("embedding")
        if not isinstance(emb, dict):
            raise RetrievalError(
                "invalid_embedding_response",
                "Gemini embedContent response missing 'embedding'.",
                502,
            )
        return self._validate_vector(emb.get("values"))

    async def embed_batch(self, texts: list[str]) -> EmbeddingResult:
        if not texts:
            return EmbeddingResult(
                vectors=[],
                provider=self.provider_name,
                model=self.model,
                dimensions=self.dimensions,
                total_tokens_estimated=0,
                attempts=0,
            )
        all_vectors: list[list[float]] = []
        total_attempts = 0
        url = f"{self.base_url}/models/{self.model}:batchEmbedContents"
        for start in range(0, len(texts), self.max_batch_size):
            batch = texts[start : start + self.max_batch_size]
            payload = {
                "requests": [
                    {
                        "model": f"models/{self.model}",
                        "content": {"parts": [{"text": text}]},
                        "outputDimensionality": self.dimensions,
                    }
                    for text in batch
                ]
            }
            data, attempts = await self._post_json(url, payload)
            total_attempts += attempts
            embeddings = data.get("embeddings")
            if not isinstance(embeddings, list) or len(embeddings) != len(batch):
                raise RetrievalError(
                    "invalid_embedding_response",
                    "Gemini batchEmbedContents returned mismatched embedding count.",
                    502,
                )
            for item in embeddings:
                if not isinstance(item, dict):
                    raise RetrievalError(
                        "invalid_embedding_response",
                        "Malformed embedding entry in batch response.",
                        502,
                    )
                all_vectors.append(self._validate_vector(item.get("values")))
        est_tokens = sum(max(1, len(t) // 4) for t in texts)
        return EmbeddingResult(
            vectors=all_vectors,
            provider=self.provider_name,
            model=self.model,
            dimensions=self.dimensions,
            total_tokens_estimated=est_tokens,
            attempts=total_attempts,
        )


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Resolve the configured embedding provider.

    ``auto`` uses Gemini when ``GEMINI_API_KEY`` is configured, otherwise falls back
    to the deterministic offline hash provider so core workflows/tests remain runnable
    without external keys. Groq is never selected for embeddings because it has no
    embeddings endpoint.
    """
    choice = settings.embedding_provider
    if choice == "gemini":
        if settings.gemini_api_key is None:
            raise RetrievalError(
                "embedding_provider_not_configured",
                "EMBEDDING_PROVIDER=gemini requires GEMINI_API_KEY.",
                503,
            )
        return GeminiEmbeddingProvider(
            api_key=settings.gemini_api_key.get_secret_value(),
            model=settings.embedding_model,
            dimensions=settings.embedding_dimensions,
            base_url=settings.gemini_base_url,
            timeout_seconds=settings.embedding_timeout_seconds,
            max_retries=settings.embedding_max_retries,
            retry_backoff_seconds=settings.embedding_retry_backoff_seconds,
            max_batch_size=settings.embedding_max_batch_size,
        )
    if choice == "auto" and settings.gemini_api_key is not None:
        return GeminiEmbeddingProvider(
            api_key=settings.gemini_api_key.get_secret_value(),
            model=settings.embedding_model,
            dimensions=settings.embedding_dimensions,
            base_url=settings.gemini_base_url,
            timeout_seconds=settings.embedding_timeout_seconds,
            max_retries=settings.embedding_max_retries,
            retry_backoff_seconds=settings.embedding_retry_backoff_seconds,
            max_batch_size=settings.embedding_max_batch_size,
        )
    return DeterministicHashEmbeddingProvider(dimensions=settings.embedding_dimensions)
