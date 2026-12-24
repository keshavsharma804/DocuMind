"""Model-independent structured planning providers (heuristic, Gemini, Groq)."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import Settings
from app.planning.errors import PlanningError
from app.planning.schemas import (
    DiagramType,
    SourceReference,
    TaskType,
)

ProviderTask = Literal["classify_and_plan"]

_PROVIDER_STATUS: dict[str, int] = {
    "provider_timeout": 504,
    "rate_limited": 503,
    "token_limit": 422,
    "invalid_response": 502,
    "schema_validation_error": 502,
    "provider_unavailable": 503,
    "provider_not_configured": 503,
    "provider_bad_request": 422,
}


class ProviderError(PlanningError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        attempts: int = 0,
    ) -> None:
        super().__init__(code, message, _PROVIDER_STATUS.get(code, 502))
        self.retryable = retryable
        self.attempts = attempts


class ProviderSectionDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    section_id: str | None = None
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=2000)
    required: bool = True
    required_content: list[str] = Field(default_factory=list, max_length=20)
    expected_content_types: list[str] = Field(default_factory=list, max_length=20)
    source_references: list[SourceReference] = Field(default_factory=list, max_length=20)


class ProviderAssumptionDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1, max_length=1000)
    rationale: str = Field(min_length=1, max_length=1000)


class ProviderMissingInfoDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str = Field(min_length=1, max_length=1000)
    impact: str = Field(default="May reduce plan completeness.", max_length=1000)
    blocking: bool = False
    clarification_question: str | None = Field(default=None, max_length=1000)


class ProviderDiagramDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diagram_type: DiagramType
    title: str = Field(min_length=1, max_length=200)
    section_id: str | None = None
    concepts: list[str] = Field(default_factory=list, max_length=20)
    rationale: str = Field(min_length=1, max_length=1000)


class ProviderPlanDraft(BaseModel):
    """Structured output requested from every planning provider."""

    model_config = ConfigDict(extra="forbid")

    task_type: TaskType | None = None
    document_type: str | None = None
    title: str = Field(min_length=1, max_length=500)
    executive_summary: str = Field(min_length=1, max_length=4000)
    sections: list[ProviderSectionDraft] = Field(default_factory=list, max_length=100)
    assumptions: list[ProviderAssumptionDraft] = Field(default_factory=list, max_length=30)
    missing_information: list[ProviderMissingInfoDraft] = Field(default_factory=list, max_length=50)
    suggested_diagrams: list[ProviderDiagramDraft] = Field(default_factory=list, max_length=30)


@dataclass(slots=True)
class StructuredRequest:
    task: ProviderTask
    system_prompt: str
    payload: dict[str, Any]
    response_model: type[BaseModel]


@dataclass(slots=True)
class StructuredResponse:
    data: BaseModel
    provider: str
    model: str | None
    attempts: int


class PlanningProvider:
    provider_name: str = "base"
    model: str | None = None

    async def complete(self, request: StructuredRequest) -> StructuredResponse:
        raise NotImplementedError


class HeuristicProvider(PlanningProvider):
    provider_name = "heuristic"
    model = "deterministic-v1"

    async def complete(self, request: StructuredRequest) -> StructuredResponse:
        draft = request.payload.get("heuristic_draft")
        try:
            data = request.response_model.model_validate(draft)
        except ValidationError as exc:
            raise ProviderError(
                "schema_validation_error",
                "The planning response did not match the required schema.",
                retryable=False,
                attempts=1,
            ) from exc
        return StructuredResponse(
            data=data, provider=self.provider_name, model=self.model, attempts=1
        )


def _extract_json_text(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError("No JSON object found in provider response.")
    return text[start : end + 1]


class HTTPStructuredProvider(PlanningProvider):
    provider_name = "http"
    model: str | None = None

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        timeout_seconds: float,
        max_retries: int,
        retry_backoff_seconds: float,
        max_tokens: int,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
        base_url: str | None = None,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds
        self.max_tokens = max_tokens
        self.transport = transport
        self.sleep = sleep or asyncio.sleep
        self.base_url = base_url

    def _validate_configuration(self) -> None:
        if not self.api_key or not self.model:
            raise ProviderError(
                "provider_not_configured",
                f"The {self.provider_name} planning provider is not configured.",
                retryable=False,
            )

    def _user_text(self, request: StructuredRequest) -> str:
        schema = json.dumps(request.response_model.model_json_schema(), ensure_ascii=False)
        payload = json.dumps(request.payload, ensure_ascii=False, sort_keys=True)
        return (
            "Respond with a single JSON object matching this JSON schema:\n"
            f"{schema}\n\n"
            "Planning input:\n"
            f"{payload}"
        )

    async def _send(self, request: StructuredRequest) -> str:
        raise NotImplementedError

    def _classify_status(self, status_code: int, body: str) -> ProviderError:
        lowered = body.lower()
        if status_code == 429:
            return ProviderError(
                "rate_limited",
                "The planning provider rate limit was exceeded.",
                retryable=True,
            )
        if status_code in {408, 504}:
            return ProviderError(
                "provider_timeout",
                "The planning provider timed out.",
                retryable=True,
            )
        if status_code >= 500:
            return ProviderError(
                "provider_unavailable",
                "The planning provider is temporarily unavailable.",
                retryable=True,
            )
        if status_code == 413 or (
            status_code in {400, 422}
            and any(
                marker in lowered
                for marker in ("token", "context length", "too large", "max_tokens")
            )
        ):
            return ProviderError(
                "token_limit",
                "The planning request exceeded the provider token limit.",
                retryable=False,
            )
        if status_code in {401, 403}:
            return ProviderError(
                "provider_not_configured",
                f"The {self.provider_name} planning provider rejected its configured credentials.",
                retryable=False,
            )
        return ProviderError(
            "provider_bad_request",
            "The planning provider rejected the structured request.",
            retryable=False,
        )

    async def _http_call(
        self, method_url: str, headers: dict[str, str], body: dict[str, Any]
    ) -> tuple[int, str]:
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                transport=self.transport,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                response = await client.post(method_url, headers=headers, json=body)
                return response.status_code, response.text
        except httpx.TimeoutException as exc:
            raise ProviderError(
                "provider_timeout",
                "The planning provider timed out.",
                retryable=True,
            ) from exc
        except httpx.RequestError as exc:
            raise ProviderError(
                "provider_unavailable",
                "The planning provider could not be reached.",
                retryable=True,
            ) from exc

    async def complete(self, request: StructuredRequest) -> StructuredResponse:
        self._validate_configuration()
        last_error: ProviderError | None = None
        attempts = 0
        for attempt in range(self.max_retries + 1):
            attempts = attempt + 1
            try:
                raw = await self._send(request)
                try:
                    parsed = json.loads(_extract_json_text(raw))
                except (ValueError, json.JSONDecodeError) as exc:
                    raise ProviderError(
                        "invalid_response",
                        "The planning provider returned an invalid JSON response.",
                        retryable=True,
                    ) from exc
                try:
                    data = request.response_model.model_validate(parsed)
                except ValidationError as exc:
                    raise ProviderError(
                        "schema_validation_error",
                        "The planning response did not match the required schema.",
                        retryable=True,
                    ) from exc
                return StructuredResponse(
                    data=data,
                    provider=self.provider_name,
                    model=self.model,
                    attempts=attempts,
                )
            except ProviderError as exc:
                last_error = exc
                exc.attempts = attempts
                if not exc.retryable or attempt >= self.max_retries:
                    raise
                delay = self.retry_backoff_seconds * (2**attempt)
                if delay > 0:
                    await self.sleep(delay)
        assert last_error is not None
        raise last_error


class GeminiPlanningProvider(HTTPStructuredProvider):
    provider_name = "gemini"
    default_base_url = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, *, base_url: str | None = None, **kwargs: Any) -> None:
        super().__init__(base_url=base_url, **kwargs)

    async def _send(self, request: StructuredRequest) -> str:
        base = (self.base_url or self.default_base_url).rstrip("/")
        url = f"{base}/models/{self.model}:generateContent"
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": request.system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": self._user_text(request)}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0,
                "maxOutputTokens": self.max_tokens,
            },
        }
        status_code, raw = await self._http_call(
            url, {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}, body
        )
        if status_code >= 400:
            raise self._classify_status(status_code, raw)
        try:
            payload = json.loads(raw)
            candidates = payload.get("candidates") or []
            if not candidates:
                raise ProviderError(
                    "invalid_response",
                    "The planning provider returned no response candidate.",
                    retryable=True,
                )
            candidate = candidates[0]
            finish_reason = str(candidate.get("finishReason", "")).upper()
            if finish_reason == "MAX_TOKENS":
                raise ProviderError(
                    "token_limit",
                    "The planning response exceeded the provider token limit.",
                    retryable=False,
                )
            parts = candidate.get("content", {}).get("parts") or []
            text = "".join(str(part.get("text", "")) for part in parts)
        except ProviderError:
            raise
        except (ValueError, TypeError, AttributeError) as exc:
            raise ProviderError(
                "invalid_response",
                "The planning provider returned an unexpected envelope.",
                retryable=True,
            ) from exc
        if not text.strip():
            raise ProviderError(
                "invalid_response",
                "The planning provider returned an empty response.",
                retryable=True,
            )
        return text


class GroqPlanningProvider(HTTPStructuredProvider):
    provider_name = "groq"
    default_base_url = "https://api.groq.com/openai/v1"

    def __init__(self, *, base_url: str | None = None, **kwargs: Any) -> None:
        super().__init__(base_url=base_url, **kwargs)

    async def _send(self, request: StructuredRequest) -> str:
        base = (self.base_url or self.default_base_url).rstrip("/")
        url = f"{base}/chat/completions"
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": self._user_text(request)},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0,
            "max_tokens": self.max_tokens,
        }
        status_code, raw = await self._http_call(
            url,
            {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            body,
        )
        if status_code >= 400:
            raise self._classify_status(status_code, raw)
        try:
            payload = json.loads(raw)
            choices = payload.get("choices") or []
            if not choices:
                raise ProviderError(
                    "invalid_response",
                    "The planning provider returned no response choice.",
                    retryable=True,
                )
            choice = choices[0]
            if str(choice.get("finish_reason", "")).lower() == "length":
                raise ProviderError(
                    "token_limit",
                    "The planning response exceeded the provider token limit.",
                    retryable=False,
                )
            text = str(choice.get("message", {}).get("content", ""))
        except ProviderError:
            raise
        except (ValueError, TypeError, AttributeError) as exc:
            raise ProviderError(
                "invalid_response",
                "The planning provider returned an unexpected envelope.",
                retryable=True,
            ) from exc
        if not text.strip():
            raise ProviderError(
                "invalid_response",
                "The planning provider returned an empty response.",
                retryable=True,
            )
        return text


def _secret_value(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "get_secret_value"):
        raw = value.get_secret_value()
    else:
        raw = str(value)
    raw = raw.strip()
    return raw or None


def build_planning_provider(
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    sleep: Callable[[float], Awaitable[None]] | None = None,
) -> PlanningProvider:
    name = settings.planning_provider
    gemini_key = _secret_value(settings.gemini_api_key)
    groq_key = _secret_value(settings.groq_api_key)
    if name == "auto":
        if gemini_key:
            name = "gemini"
        elif groq_key:
            name = "groq"
        else:
            return HeuristicProvider()
    if name == "heuristic":
        return HeuristicProvider()
    common = {
        "timeout_seconds": settings.planning_timeout_seconds,
        "max_retries": settings.planning_max_retries,
        "retry_backoff_seconds": settings.planning_retry_backoff_seconds,
        "max_tokens": settings.planning_max_tokens,
        "transport": transport,
        "sleep": sleep,
    }
    if name == "gemini":
        if not gemini_key:
            raise ProviderError(
                "provider_not_configured",
                "The gemini planning provider is not configured.",
                retryable=False,
            )
        return GeminiPlanningProvider(
            api_key=gemini_key,
            model=settings.gemini_model,
            base_url=settings.gemini_base_url,
            **common,
        )
    if name == "groq":
        if not groq_key:
            raise ProviderError(
                "provider_not_configured",
                "The groq planning provider is not configured.",
                retryable=False,
            )
        return GroqPlanningProvider(
            api_key=groq_key,
            model=settings.groq_model,
            base_url=settings.groq_base_url,
            **common,
        )
    raise ProviderError(
        "provider_not_configured",
        f"Unsupported planning provider: {name}.",
        retryable=False,
    )
