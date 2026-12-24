"""Phase 10D vision inference adapters for Gemini and Groq.

Concrete :class:`VisionAnalysisProvider` implementations that interpret extracted
video frames. Both reuse :class:`app.generation.providers.HTTPStructuredProvider`
for HTTP transport, retry/backoff, status classification and structured JSON
validation, so no retry logic is duplicated. Image inputs are sent as
multimodal content (Gemini ``inlineData`` / Groq ``image_url`` data URIs).

No Google or Groq SDK is added; the existing ``httpx`` client is used.
API keys are never logged and image payloads are never persisted.
"""

from __future__ import annotations

import base64
import json
import logging
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Settings
from app.generation.providers import (
    HTTPStructuredProvider,
    ProviderError,
    StructuredRequest,
    TokenUsage,
)
from app.ingestion.frame_extraction import (
    ExtractedFrameRecord,
    VisionAnalysisProvider,
    VisualObservation,
    VisualType,
)

logger = logging.getLogger(__name__)

_MAX_RESPONSE_CHARS = 1_000_000
_IMAGE_KEY = "__vision_image_b64__"

_VISION_SYSTEM_PROMPT = (
    "You are a careful visual analyst for DocuMind. Analyze the attached video "
    "frame and describe only what is visible. Return a JSON object with these "
    "fields: visual_type (one of: diagram, flowchart, chart, table, slide, code, "
    "ui_demo, example, ambiguous), concise_description (short plain-language "
    "description), detected_elements (visible element names), relationships "
    "(connections between elements), visible_text (legible text or null), "
    "confidence (0.0 to 1.0), and limitations (uncertainties or visibility "
    "issues). Do not invent text, diagram relationships, chart values, code, or "
    "timestamps. Distinguish directly visible observations from interpretation, "
    "and state any limitations. If nothing classifiable is visible, use visual_type "
    "\"ambiguous\" with a low confidence."
)


_VISION_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "visual_type": {
            "type": "string",
            "enum": [
                "diagram",
                "flowchart",
                "chart",
                "table",
                "slide",
                "code",
                "ui_demo",
                "example",
                "ambiguous",
            ],
        },
        "concise_description": {"type": "string"},
        "detected_elements": {"type": "array", "items": {"type": "string"}},
        "relationships": {"type": "array", "items": {"type": "string"}},
        "visible_text": {"type": "string"},
        "confidence": {"type": "number"},
        "limitations": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["visual_type", "concise_description"],
}


class _VisionObservationDraft(BaseModel):
    """Model-facing observation fields (identity fields are added server-side)."""

    model_config = ConfigDict(extra="forbid")

    visual_type: VisualType
    concise_description: str = Field(min_length=1, max_length=1000)
    detected_elements: list[str] = Field(default_factory=list, max_length=50)
    relationships: list[str] = Field(default_factory=list, max_length=50)
    visible_text: str | None = Field(default=None, max_length=2000)
    confidence: float = Field(ge=0.0, le=1.0)
    limitations: list[str] = Field(default_factory=list, max_length=20)


def _secret_value(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "get_secret_value"):
        raw = value.get_secret_value()
    else:
        raw = str(value)
    raw = (raw or "").strip()
    return raw or None


def _estimate_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4)


class _VisionHttpProvider(HTTPStructuredProvider):
    """Base for vision providers that send one image plus a text prompt."""

    def __init__(self, *, max_image_size_bytes: int, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.max_image_size_bytes = max_image_size_bytes
        # Usage/latency captured from the most recent successful analyze_frame call.
        self._last_usage: TokenUsage | None = None
        self._last_latency_ms: int = 0
        self._last_provider_name: str | None = None
        self._last_model: str | None = None

    async def analyze_frame(
        self, *, image_bytes: bytes, frame: ExtractedFrameRecord
    ) -> VisualObservation:
        if len(image_bytes) > self.max_image_size_bytes:
            raise ProviderError(
                "invalid_request",
                f"Image size {len(image_bytes)} bytes exceeds the vision limit "
                f"{self.max_image_size_bytes} bytes.",
                retryable=False,
            )
        context = {
            "source_id": frame.source_id,
            "frame_id": frame.frame_id,
            "timestamp_ms": frame.timestamp_ms,
            "chapter_id": frame.chapter_id,
            "missing_visual_ref_id": frame.missing_visual_ref_id,
        }
        request = StructuredRequest(
            task="analyze_frame",
            system_prompt=_VISION_SYSTEM_PROMPT,
            payload={**context, _IMAGE_KEY: base64.b64encode(image_bytes).decode("ascii")},
            response_model=_VisionObservationDraft,
            max_tokens_override=self.max_tokens,
        )
        response = await self.complete(request)
        draft: _VisionObservationDraft = response.data  # validated by complete()
        # Capture usage/latency for the pipeline's cost/usage reporting.
        self._last_usage = response.usage
        self._last_latency_ms = response.latency_ms
        self._last_provider_name = self.provider_name
        self._last_model = self.model
        # Identity fields are authoritative (from the frame); perceptual fields
        # come from the validated model draft.
        authoritative = VisualObservation(
            source_id=frame.source_id,
            frame_id=frame.frame_id,
            timestamp_ms=frame.timestamp_ms,
            visual_type=draft.visual_type,
            concise_description=draft.concise_description,
            detected_elements=list(draft.detected_elements),
            relationships=list(draft.relationships),
            visible_text=draft.visible_text,
            confidence=draft.confidence,
            limitations=list(draft.limitations),
            analysis_provider=self.provider_name,
            analysis_model=self.model or "unknown",
        )
        logger.info(
            "vision_frame_analyzed",
            extra={
                "provider": self.provider_name,
                "model": self.model,
                "source_id": frame.source_id,
                "frame_id": frame.frame_id,
                "timestamp_ms": frame.timestamp_ms,
                "visual_type": authoritative.visual_type,
                "confidence": authoritative.confidence,
                "latency_ms": response.latency_ms,
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
                "cost_usd": response.usage.cost_usd,
            },
        )
        return authoritative

    def _context_text(self, request: StructuredRequest) -> str:
        context = {k: v for k, v in request.payload.items() if k != _IMAGE_KEY}
        return (
            "Analyze the attached video frame and return a single JSON object "
            "matching the VisualObservation schema.\n"
            "Frame context:\n"
            f"{json.dumps(context, ensure_ascii=False, sort_keys=True)}"
        )


class GeminiVisionProvider(_VisionHttpProvider):
    provider_name = "gemini"
    default_base_url = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, *, base_url: str | None = None, **kwargs: Any) -> None:
        super().__init__(base_url=base_url, **kwargs)

    async def _send(self, request: StructuredRequest) -> tuple[str, int | None, int | None]:
        base = (self.base_url or self.default_base_url).rstrip("/")
        url = f"{base}/models/{self.model}:generateContent"
        image_b64 = request.payload[_IMAGE_KEY]
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": request.system_prompt}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": self._context_text(request)},
                        {
                            "inlineData": {
                                "mimeType": "image/png",
                                "data": image_b64,
                            }
                        },
                    ],
                }
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": _VISION_RESPONSE_SCHEMA,
                "temperature": 0,
                "maxOutputTokens": request.max_tokens_override or self.max_tokens,
            },
        }
        status_code, raw = await self._http_call(
            url,
            {"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
            body,
        )
        if status_code >= 400:
            raise self._classify_status(status_code, raw)
        try:
            payload = json.loads(raw)
            candidates = payload.get("candidates") or []
            if not candidates:
                raise ProviderError(
                    "invalid_response",
                    "The vision provider returned no response candidate.",
                    retryable=True,
                )
            candidate = candidates[0]
            finish_reason = str(candidate.get("finishReason", "")).upper()
            if finish_reason == "MAX_TOKENS":
                raise ProviderError(
                    "token_limit",
                    "The vision response exceeded the provider token limit.",
                    retryable=False,
                )
            parts = candidate.get("content", {}).get("parts") or []
            text = "".join(str(part.get("text", "")) for part in parts)
            usage = payload.get("usageMetadata") or {}
            input_tokens = usage.get("promptTokenCount")
            output_tokens = usage.get("candidatesTokenCount")
        except ProviderError:
            raise
        except (ValueError, TypeError, AttributeError) as exc:
            raise ProviderError(
                "invalid_response",
                "The vision provider returned an unexpected envelope.",
                retryable=True,
            ) from exc
        if not text.strip():
            raise ProviderError(
                "invalid_response",
                "The vision provider returned an empty response.",
                retryable=True,
            )
        return (
            text,
            int(input_tokens) if isinstance(input_tokens, (int, float)) else None,
            int(output_tokens) if isinstance(output_tokens, (int, float)) else None,
        )


class GroqVisionProvider(_VisionHttpProvider):
    provider_name = "groq"
    default_base_url = "https://api.groq.com/openai/v1"

    def __init__(self, *, base_url: str | None = None, **kwargs: Any) -> None:
        super().__init__(base_url=base_url, **kwargs)

    async def _send(self, request: StructuredRequest) -> tuple[str, int | None, int | None]:
        base = (self.base_url or self.default_base_url).rstrip("/")
        url = f"{base}/chat/completions"
        image_b64 = request.payload[_IMAGE_KEY]
        data_uri = f"data:image/png;base64,{image_b64}"
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": self._context_text(request)},
                        {"type": "image_url", "image_url": {"url": data_uri}},
                    ],
                },
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0,
            "max_tokens": request.max_tokens_override or self.max_tokens,
        }
        status_code, raw = await self._http_call(
            url,
            {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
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
                    "The vision provider returned no response choice.",
                    retryable=True,
                )
            choice = choices[0]
            if str(choice.get("finish_reason", "")).lower() == "length":
                raise ProviderError(
                    "token_limit",
                    "The vision response exceeded the provider token limit.",
                    retryable=False,
                )
            text = str(choice.get("message", {}).get("content", ""))
            usage = payload.get("usage") or {}
            input_tokens = usage.get("prompt_tokens")
            output_tokens = usage.get("completion_tokens")
        except ProviderError:
            raise
        except (ValueError, TypeError, AttributeError) as exc:
            raise ProviderError(
                "invalid_response",
                "The vision provider returned an unexpected envelope.",
                retryable=True,
            ) from exc
        if not text.strip():
            raise ProviderError(
                "invalid_response",
                "The vision provider returned an empty response.",
                retryable=True,
            )
        return (
            text,
            int(input_tokens) if isinstance(input_tokens, (int, float)) else None,
            int(output_tokens) if isinstance(output_tokens, (int, float)) else None,
        )


class VisionAnalysisFallback:
    """Try the primary vision provider, then the fallback on recoverable errors.

    Authentication errors, invalid requests and malformed input are treated as
    non-recoverable and are NOT retried on the fallback provider.
    """

    def __init__(
        self,
        primary: VisionAnalysisProvider,
        fallback: VisionAnalysisProvider | None = None,
    ) -> None:
        self.primary = primary
        self.fallback = fallback

    async def analyze_frame(
        self, *, image_bytes: bytes, frame: ExtractedFrameRecord
    ) -> VisualObservation:
        providers: list[VisionAnalysisProvider] = [self.primary]
        if self.fallback is not None:
            providers.append(self.fallback)

        last_error: ProviderError | None = None
        for provider in providers:
            try:
                observation = await provider.analyze_frame(
                    image_bytes=image_bytes, frame=frame
                )
                # Expose the serving provider's usage/latency on the wrapper so
                # callers can read cost metadata regardless of fallback.
                self._last_usage = getattr(provider, "_last_usage", None)
                self._last_latency_ms = int(
                    getattr(provider, "_last_latency_ms", 0) or 0
                )
                self._last_provider_name = getattr(
                    provider, "provider_name", None
                ) or self.provider_name
                self._last_model = getattr(provider, "model", None)
                return observation
            except ProviderError as exc:
                last_error = exc
                if not exc.retryable:
                    break
                continue
        if last_error is not None:
            raise last_error
        raise ProviderError(
            "provider_unavailable",
            "No vision provider is available to analyze the frame.",
            retryable=False,
        )


def _pricing_pair(
    input_cost: float | None, output_cost: float | None
) -> tuple[float | None, float | None]:
    if input_cost is None or output_cost is None:
        return None, None
    return input_cost, output_cost


def build_vision_provider(settings: Settings) -> VisionAnalysisFallback | None:
    """Build the configured primary (+ optional fallback) vision provider.

    Returns ``None`` when no vision credentials are configured, so ordinary
    transcript-only ingestion is unaffected.
    """
    primary_name = settings.vision_primary_provider
    fallback_name = settings.vision_fallback_provider

    def _build(
        name: Literal["gemini", "groq"], *, model: str
    ) -> VisionAnalysisProvider | None:
        if name == "gemini":
            api_key = _secret_value(settings.gemini_api_key)
            if not api_key:
                return None
            input_cost, output_cost = _pricing_pair(
                settings.vision_gemini_input_cost_usd_per_million,
                settings.vision_gemini_output_cost_usd_per_million,
            )
            return GeminiVisionProvider(
                api_key=api_key,
                model=model,
                base_url=settings.gemini_base_url,
                timeout_seconds=settings.vision_timeout_seconds,
                max_retries=settings.vision_max_retries,
                retry_backoff_seconds=settings.vision_retry_backoff_seconds,
                max_tokens=settings.vision_max_output_tokens,
                max_image_size_bytes=settings.vision_max_image_size_bytes,
                input_cost_usd_per_million=input_cost,
                output_cost_usd_per_million=output_cost,
            )
        if name == "groq":
            api_key = _secret_value(settings.groq_api_key)
            if not api_key:
                return None
            input_cost, output_cost = _pricing_pair(
                settings.vision_groq_input_cost_usd_per_million,
                settings.vision_groq_output_cost_usd_per_million,
            )
            return GroqVisionProvider(
                api_key=api_key,
                model=model,
                base_url=settings.groq_base_url,
                timeout_seconds=settings.vision_timeout_seconds,
                max_retries=settings.vision_max_retries,
                retry_backoff_seconds=settings.vision_retry_backoff_seconds,
                max_tokens=settings.vision_max_output_tokens,
                max_image_size_bytes=settings.vision_max_image_size_bytes,
                input_cost_usd_per_million=input_cost,
                output_cost_usd_per_million=output_cost,
            )
        return None

    primary: VisionAnalysisProvider | None = None
    if primary_name == "gemini":
        primary = _build("gemini", model=settings.vision_primary_model)
    elif primary_name == "groq":
        primary = _build("groq", model=settings.vision_primary_model)
    elif primary_name == "auto":
        if _secret_value(settings.gemini_api_key):
            primary = _build("gemini", model=settings.vision_primary_model)
        elif _secret_value(settings.groq_api_key):
            primary = _build("groq", model=settings.vision_primary_model)
    # primary_name == "none" leaves primary as None.

    fallback: VisionAnalysisProvider | None = None
    if fallback_name == "gemini":
        fallback = _build("gemini", model=settings.vision_fallback_model)
    elif fallback_name == "groq":
        fallback = _build("groq", model=settings.vision_fallback_model)
    elif fallback_name == "auto" and primary is not None:
        # Prefer Groq as fallback when Gemini is primary; otherwise the other keyed provider.
        if (
            primary.provider_name != "groq"
            and _secret_value(settings.groq_api_key)
        ):
            fallback = _build("groq", model=settings.vision_fallback_model)
        elif (
            primary.provider_name != "gemini"
            and _secret_value(settings.gemini_api_key)
        ):
            fallback = _build("gemini", model=settings.vision_fallback_model)

    if primary is None:
        return None
    return VisionAnalysisFallback(primary=primary, fallback=fallback)
