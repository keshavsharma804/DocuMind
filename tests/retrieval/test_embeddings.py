"""Unit tests for Phase 5 embedding providers and vector validation."""

import json
import math

import httpx
import pytest
from app.core.config import Settings
from app.retrieval.embeddings import (
    DeterministicHashEmbeddingProvider,
    GeminiEmbeddingProvider,
    build_embedding_provider,
    cosine_similarity,
    l2_normalize,
)
from app.retrieval.errors import RetrievalError
from pydantic import SecretStr


def _settings(**overrides) -> Settings:
    base = {
        "postgres_user": "documind",
        "postgres_password": SecretStr("test-password"),
        "gemini_api_key": None,
        "groq_api_key": None,
    }
    base.update(overrides)
    return Settings(**base)


async def test_hash_embedding_provider_deterministic_and_normalized():
    provider = DeterministicHashEmbeddingProvider(dimensions=64)
    a = await provider.embed_text("POST /api/v1/projects user_id JWT")
    b = await provider.embed_text("POST /api/v1/projects user_id JWT")
    c = await provider.embed_text("Kubernetes GPU autoscaling")

    assert len(a) == 64
    assert a == b
    assert math.isclose(sum(x * x for x in a), 1.0, rel_tol=1e-5)
    assert cosine_similarity(a, b) > 0.999
    assert cosine_similarity(a, c) < cosine_similarity(a, b)

    batch = await provider.embed_batch(["alpha", "beta"])
    assert len(batch.vectors) == 2
    assert batch.dimensions == 64
    assert batch.total_tokens_estimated >= 2


def test_l2_normalize_and_cosine_reject_invalid_vectors():
    with pytest.raises(RetrievalError):
        l2_normalize([])
    with pytest.raises(RetrievalError):
        l2_normalize([float("nan"), 1.0])
    with pytest.raises(RetrievalError):
        cosine_similarity([1.0, 0.0], [1.0, 0.0, 0.0])


async def test_gemini_embedding_provider_mocked_single_and_batch():
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        body = json.loads(request.content.decode("utf-8"))
        if request.url.path.endswith(":embedContent"):
            assert body["outputDimensionality"] == 4
            return httpx.Response(
                200, json={"embedding": {"values": [3.0, 4.0, 0.0, 0.0]}}
            )
        if request.url.path.endswith(":batchEmbedContents"):
            assert len(body["requests"]) == 2
            return httpx.Response(
                200,
                json={
                    "embeddings": [
                        {"values": [1.0, 0.0, 0.0, 0.0]},
                        {"values": [0.0, 2.0, 0.0, 0.0]},
                    ]
                },
            )
        return httpx.Response(404)

    provider = GeminiEmbeddingProvider(
        api_key="fake-key",
        model="gemini-embedding-001",
        dimensions=4,
        transport=httpx.MockTransport(handler),
    )
    vec = await provider.embed_text("PostgreSQL ACID")
    assert len(vec) == 4
    assert math.isclose(vec[0], 0.6, rel_tol=1e-5)
    assert math.isclose(vec[1], 0.8, rel_tol=1e-5)

    res = await provider.embed_batch(["one", "two"])
    assert len(res.vectors) == 2
    assert math.isclose(res.vectors[1][1], 1.0, rel_tol=1e-5)
    assert len(calls) == 2


async def test_gemini_embedding_provider_retries_rate_limit_and_rejects_bad_dims():
    attempts = 0

    async def no_sleep(_s: float) -> None:
        return None

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, json={"error": "rate_limit"})
        # Wrong dimension on retry to verify strict dimension check.
        return httpx.Response(200, json={"embedding": {"values": [1.0, 2.0]}})

    provider = GeminiEmbeddingProvider(
        api_key="fake-key",
        dimensions=4,
        max_retries=2,
        retry_backoff_seconds=0.0,
        transport=httpx.MockTransport(handler),
        sleep=no_sleep,
    )
    with pytest.raises(RetrievalError) as exc:
        await provider.embed_text("test")
    assert exc.value.code == "embedding_dimension_mismatch"
    assert attempts == 2


def test_build_embedding_provider_selection():
    offline = build_embedding_provider(_settings(embedding_provider="auto"))
    assert offline.provider_name == "hash"

    with pytest.raises(RetrievalError) as exc:
        build_embedding_provider(_settings(embedding_provider="gemini"))
    assert exc.value.code == "embedding_provider_not_configured"
