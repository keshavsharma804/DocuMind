import json

import httpx
import pytest
from app.planning.providers import (
    GeminiPlanningProvider,
    GroqPlanningProvider,
    HeuristicProvider,
    ProviderError,
    ProviderPlanDraft,
    StructuredRequest,
    build_planning_provider,
)


def _draft_payload(title: str = "Planned document") -> dict:
    return ProviderPlanDraft(
        title=title,
        executive_summary="Deterministic plan summary.",
        sections=[],
    ).model_dump(mode="json")


def _request(title: str = "Planned document") -> StructuredRequest:
    return StructuredRequest(
        task="classify_and_plan",
        system_prompt="Return a structured document plan.",
        payload={"heuristic_draft": _draft_payload(title)},
        response_model=ProviderPlanDraft,
    )


def _gemini_envelope(content: str, finish_reason: str = "STOP") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "candidates": [
                {
                    "finishReason": finish_reason,
                    "content": {"parts": [{"text": content}]},
                }
            ]
        },
    )


def _groq_envelope(content: str, finish_reason: str = "stop") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [
                {
                    "finish_reason": finish_reason,
                    "message": {"content": content},
                }
            ]
        },
    )


class SleepRecorder:
    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)


def _gemini(handler, *, max_retries: int = 0, sleep=None, max_tokens: int = 512):
    return GeminiPlanningProvider(
        api_key="gemini-test-key",
        model="gemini-test-model",
        timeout_seconds=1,
        max_retries=max_retries,
        retry_backoff_seconds=0.25,
        max_tokens=max_tokens,
        base_url="https://gemini.test/v1beta",
        transport=httpx.MockTransport(handler),
        sleep=sleep,
    )


def _groq(handler, *, max_retries: int = 0, sleep=None):
    return GroqPlanningProvider(
        api_key="groq-test-key",
        model="groq-test-model",
        timeout_seconds=1,
        max_retries=max_retries,
        retry_backoff_seconds=0.25,
        max_tokens=256,
        base_url="https://groq.test/openai/v1",
        transport=httpx.MockTransport(handler),
        sleep=sleep,
    )


async def test_heuristic_provider_returns_deterministic_baseline():
    provider = HeuristicProvider()
    first = await provider.complete(_request())
    second = await provider.complete(_request())
    assert first.data.model_dump() == second.data.model_dump()
    assert first.provider == second.provider == "heuristic"
    assert first.model == second.model == "deterministic-v1"
    assert first.attempts == second.attempts == 1


async def test_gemini_provider_sends_json_mode_request_and_parses_fenced_json():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["api_key"] = request.headers.get("x-goog-api-key")
        captured["body"] = json.loads(request.content)
        content = "```json\n" + json.dumps(_draft_payload("Gemini title")) + "\n```"
        return _gemini_envelope(content)

    response = await _gemini(handler, max_tokens=777).complete(_request())
    assert response.provider == "gemini"
    assert response.model == "gemini-test-model"
    assert response.attempts == 1
    assert response.data.title == "Gemini title"

    assert captured["url"] == (
        "https://gemini.test/v1beta/models/gemini-test-model:generateContent"
    )
    assert captured["api_key"] == "gemini-test-key"
    body = captured["body"]
    assert body["systemInstruction"]["parts"][0]["text"] == (
        "Return a structured document plan."
    )
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["temperature"] == 0
    assert body["generationConfig"]["maxOutputTokens"] == 777
    user_text = body["contents"][0]["parts"][0]["text"]
    assert "Respond with a single JSON object matching this JSON schema" in user_text
    assert "heuristic_draft" in user_text


async def test_groq_provider_sends_json_object_request_and_parses_content():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content)
        return _groq_envelope(json.dumps(_draft_payload("Groq title")))

    response = await _groq(handler).complete(_request())
    assert response.provider == "groq"
    assert response.model == "groq-test-model"
    assert response.attempts == 1
    assert response.data.title == "Groq title"

    assert captured["url"] == "https://groq.test/openai/v1/chat/completions"
    assert captured["authorization"] == "Bearer groq-test-key"
    body = captured["body"]
    assert body["model"] == "groq-test-model"
    assert body["response_format"] == {"type": "json_object"}
    assert body["temperature"] == 0
    assert body["max_tokens"] == 256
    assert body["messages"][0] == {
        "role": "system",
        "content": "Return a structured document plan.",
    }
    assert "Planning input:" in body["messages"][1]["content"]


async def test_provider_timeout_is_retried_and_classified():
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ReadTimeout("timed out", request=request)

    sleep = SleepRecorder()
    with pytest.raises(ProviderError) as exc_info:
        await _gemini(handler, max_retries=2, sleep=sleep).complete(_request())
    error = exc_info.value
    assert error.code == "provider_timeout"
    assert error.status_code == 504
    assert error.retryable is True
    assert error.attempts == 3
    assert attempts == 3
    assert sleep.delays == [0.25, 0.5]


async def test_rate_limit_retries_then_succeeds_and_exhaustion_is_classified():
    calls = 0

    def flaky(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, json={"error": {"message": "rate limit"}})
        return _gemini_envelope(json.dumps(_draft_payload("After retry")))

    sleep = SleepRecorder()
    response = await _gemini(flaky, max_retries=1, sleep=sleep).complete(_request())
    assert response.attempts == 2
    assert response.data.title == "After retry"
    assert sleep.delays == [0.25]

    def always_limited(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": {"message": "rate limit"}})

    sleep = SleepRecorder()
    with pytest.raises(ProviderError) as exc_info:
        await _gemini(always_limited, max_retries=1, sleep=sleep).complete(_request())
    assert exc_info.value.code == "rate_limited"
    assert exc_info.value.status_code == 503
    assert exc_info.value.attempts == 2
    assert sleep.delays == [0.25]


async def test_token_limit_errors_are_not_retried():
    sleep = SleepRecorder()

    def request_too_large(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={"error": {"message": "maximum context length exceeded"}},
        )

    with pytest.raises(ProviderError) as exc_info:
        await _gemini(request_too_large, max_retries=2, sleep=sleep).complete(
            _request()
        )
    assert exc_info.value.code == "token_limit"
    assert exc_info.value.status_code == 422
    assert exc_info.value.attempts == 1
    assert sleep.delays == []

    def max_tokens_finish(request: httpx.Request) -> httpx.Response:
        return _gemini_envelope(
            json.dumps(_draft_payload()), finish_reason="MAX_TOKENS"
        )

    with pytest.raises(ProviderError) as exc_info:
        await _gemini(max_tokens_finish, max_retries=2, sleep=sleep).complete(
            _request()
        )
    assert exc_info.value.code == "token_limit"
    assert exc_info.value.attempts == 1

    def groq_length_finish(request: httpx.Request) -> httpx.Response:
        return _groq_envelope(json.dumps(_draft_payload()), finish_reason="length")

    with pytest.raises(ProviderError) as exc_info:
        await _groq(groq_length_finish, max_retries=1, sleep=sleep).complete(_request())
    assert exc_info.value.code == "token_limit"
    assert exc_info.value.attempts == 1


async def test_invalid_json_is_retried_then_classified():
    sleep = SleepRecorder()

    def invalid_json(request: httpx.Request) -> httpx.Response:
        return _gemini_envelope("this is not JSON")

    with pytest.raises(ProviderError) as exc_info:
        await _gemini(invalid_json, max_retries=1, sleep=sleep).complete(_request())
    assert exc_info.value.code == "invalid_response"
    assert exc_info.value.status_code == 502
    assert exc_info.value.attempts == 2
    assert len(sleep.delays) == 1


async def test_schema_validation_error_is_retried_then_classified():
    sleep = SleepRecorder()

    def wrong_schema(request: httpx.Request) -> httpx.Response:
        return _gemini_envelope(json.dumps({"title": "Missing required summary"}))

    with pytest.raises(ProviderError) as exc_info:
        await _gemini(wrong_schema, max_retries=1, sleep=sleep).complete(_request())
    assert exc_info.value.code == "schema_validation_error"
    assert exc_info.value.status_code == 502
    assert exc_info.value.attempts == 2
    assert len(sleep.delays) == 1


async def test_server_errors_retry_then_exhaust_as_provider_unavailable():
    calls = 0

    def fail(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(503, json={"error": {"message": "unavailable"}})

    sleep = SleepRecorder()
    with pytest.raises(ProviderError) as exc_info:
        await _gemini(fail, max_retries=1, sleep=sleep).complete(_request())
    assert exc_info.value.code == "provider_unavailable"
    assert exc_info.value.status_code == 503
    assert exc_info.value.attempts == 2
    assert calls == 2


@pytest.mark.parametrize(
    ("response", "expected_code"),
    [
        (httpx.Response(200, json={"candidates": []}), "invalid_response"),
        (_gemini_envelope(""), "invalid_response"),
        (
            httpx.Response(401, json={"error": {"message": "bad key"}}),
            "provider_not_configured",
        ),
        (
            httpx.Response(400, json={"error": {"message": "malformed request"}}),
            "provider_bad_request",
        ),
    ],
)
async def test_other_provider_failures_are_classified(response, expected_code):
    def handler(request: httpx.Request) -> httpx.Response:
        return response

    with pytest.raises(ProviderError) as exc_info:
        await _gemini(handler, max_retries=0).complete(_request())
    assert exc_info.value.code == expected_code
    assert exc_info.value.attempts == 1


async def test_groq_classifies_rate_limit_and_schema_errors():
    def limited(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": {"message": "rate limit"}})

    with pytest.raises(ProviderError) as exc_info:
        await _groq(limited, max_retries=0).complete(_request())
    assert exc_info.value.code == "rate_limited"
    assert exc_info.value.status_code == 503

    def bad_schema(request: httpx.Request) -> httpx.Response:
        return _groq_envelope('{"title": "Missing summary"}')

    with pytest.raises(ProviderError) as exc_info:
        await _groq(bad_schema, max_retries=0).complete(_request())
    assert exc_info.value.code == "schema_validation_error"


async def test_provider_without_credentials_is_not_configured():
    provider = GeminiPlanningProvider(
        api_key="",
        model="gemini-test-model",
        timeout_seconds=1,
        max_retries=0,
        retry_backoff_seconds=0,
        max_tokens=128,
    )
    with pytest.raises(ProviderError) as exc_info:
        await provider.complete(_request())
    assert exc_info.value.code == "provider_not_configured"
    assert exc_info.value.status_code == 503


def test_provider_factory_selection_and_missing_configuration(make_settings):
    no_keys = make_settings(
        gemini_api_key=None, groq_api_key=None, planning_provider="auto"
    )
    assert isinstance(build_planning_provider(no_keys), HeuristicProvider)

    gemini = make_settings(
        planning_provider="auto",
        gemini_api_key="gemini-test-key",
        groq_api_key="groq-test-key",
    )
    selected = build_planning_provider(gemini)
    assert isinstance(selected, GeminiPlanningProvider)
    assert selected.model == gemini.gemini_model

    groq = make_settings(
        planning_provider="auto",
        gemini_api_key="   ",
        groq_api_key="groq-test-key",
    )
    selected = build_planning_provider(groq)
    assert isinstance(selected, GroqPlanningProvider)
    assert selected.model == groq.groq_model

    explicit_heuristic = make_settings(
        planning_provider="heuristic",
        gemini_api_key="gemini-test-key",
        groq_api_key="groq-test-key",
    )
    assert isinstance(build_planning_provider(explicit_heuristic), HeuristicProvider)

    missing_gemini = make_settings(
        planning_provider="gemini", gemini_api_key=None, groq_api_key=None
    )
    with pytest.raises(ProviderError) as exc_info:
        build_planning_provider(missing_gemini)
    assert exc_info.value.code == "provider_not_configured"

    missing_groq = make_settings(
        planning_provider="groq", gemini_api_key=None, groq_api_key=None
    )
    with pytest.raises(ProviderError) as exc_info:
        build_planning_provider(missing_groq)
    assert exc_info.value.code == "provider_not_configured"
