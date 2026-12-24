"""Phase 8C depth profiles and content-requirement guidance for document generation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.core.config import Settings
from app.generation.errors import GenerationError
from app.planning.schemas import ContentRequirement, DetailLevel, PlanSection


@dataclass(frozen=True, slots=True)
class DepthProfile:
    """Bounded generation budget and guidance for a requested DetailLevel."""

    detail_level: DetailLevel
    min_words: int
    max_words: int
    max_section_items: int
    evidence_budget_chars: int
    max_tokens: int
    guidance: str

    def to_metadata(self) -> dict[str, Any]:
        return {
            "detail_level": self.detail_level,
            "min_words": self.min_words,
            "max_words": self.max_words,
            "max_section_items": self.max_section_items,
            "evidence_budget_chars": self.evidence_budget_chars,
            "max_tokens": self.max_tokens,
        }


DEPTH_PROFILES: dict[DetailLevel, DepthProfile] = {
    "brief": DepthProfile(
        detail_level="brief",
        min_words=80,
        max_words=180,
        max_section_items=6,
        evidence_budget_chars=2500,
        max_tokens=768,
        guidance=(
            "Keep this section concise (roughly 80-180 words). Lead with the key point, "
            "skip lengthy background, and use compact bullets where helpful."
        ),
    ),
    "standard": DepthProfile(
        detail_level="standard",
        min_words=200,
        max_words=450,
        max_section_items=12,
        evidence_budget_chars=5000,
        max_tokens=1536,
        guidance=(
            "Provide balanced coverage (roughly 200-450 words) combining clear prose, "
            "concise bullets, and grounded source evidence."
        ),
    ),
    "detailed": DepthProfile(
        detail_level="detailed",
        min_words=450,
        max_words=900,
        max_section_items=20,
        evidence_budget_chars=8000,
        max_tokens=3072,
        guidance=(
            "Provide thorough coverage (roughly 450-900 words) with deeper explanations, "
            "supporting evidence, relevant examples, and structured tables when requested."
        ),
    ),
    "comprehensive": DepthProfile(
        detail_level="comprehensive",
        min_words=800,
        max_words=1600,
        max_section_items=30,
        evidence_budget_chars=12000,
        max_tokens=4096,
        guidance=(
            "Provide exhaustive, in-depth coverage (roughly 800-1600 words) addressing "
            "nuances, definitions, worked examples, edge cases, and full source citations. "
            "Never compress this into a brief summary."
        ),
    ),
}

CONTENT_REQUIREMENT_GUIDANCE: dict[ContentRequirement, str] = {
    "simple_explanations": (
        "Explain concepts in plain, accessible language without assuming prior domain expertise."
    ),
    "technical_explanations": (
        "Include precise technical detail, mechanisms, and terminology backed by source evidence."
    ),
    "practical_examples": (
        "Include concrete examples illustrating the concepts. Label illustrative examples "
        "clearly when they are not verbatim source facts."
    ),
    "step_by_step_instructions": (
        "Use a numbered_list block for ordered, actionable steps."
    ),
    "tables": (
        "Present structured multi-column information using a table block when appropriate."
    ),
    "comparisons": (
        "Compare options or approaches side by side using a table block or clear contrast bullets."
    ),
    "key_takeaways": (
        "Summarize essential points concisely as key takeaways (bullet_list or callout)."
    ),
    "important_definitions": (
        "Define key terms explicitly using a callout, table, or clearly labeled list."
    ),
    "checklists": (
        "Provide actionable verification items as a bullet_list checklist."
    ),
    "faqs": (
        "Include common questions and grounded answers only where relevant to this section."
    ),
    "exercises_and_questions": (
        "Provide numbered review questions or practice exercises clearly marked as generated "
        "learning aids rather than source facts."
    ),
    "recommendations_and_actions": (
        "List concrete recommendations and action items using a table or numbered_list; "
        "never invent owners or due dates absent from sources."
    ),
}

_REQUIREMENT_KEYWORDS: dict[ContentRequirement, tuple[str, ...]] = {
    "simple_explanations": ("overview", "intro", "concept", "explain", "how", "guide", "basics"),
    "technical_explanations": (
        "architecture",
        "technical",
        "design",
        "api",
        "data",
        "model",
        "component",
        "interface",
        "implementation",
        "deployment",
    ),
    "practical_examples": ("example", "worked", "case", "usage", "demo", "concept", "walkthrough"),
    "step_by_step_instructions": (
        "step",
        "procedure",
        "instruction",
        "how",
        "deployment",
        "diagnostic",
        "migration",
        "runbook",
        "sop",
    ),
    "tables": (
        "metric",
        "comparison",
        "matrix",
        "endpoint",
        "schema",
        "data",
        "action",
        "milestone",
        "budget",
        "cost",
        "role",
        "risk",
        "criteria",
        "findings",
    ),
    "comparisons": ("compar", "option", "alternative", "tradeoff", "pros", "matrix", "vs"),
    "key_takeaways": ("takeaway", "summary", "conclusion", "executive", "highlight"),
    "important_definitions": ("definition", "term", "glossary", "concept", "vocabulary"),
    "checklists": ("checklist", "verification", "smoke", "criteria", "prerequisite", "acceptance"),
    "faqs": ("faq", "question", "exception", "troubleshoot", "known_issue"),
    "exercises_and_questions": ("exercise", "practice", "quiz", "question", "review"),
    "recommendations_and_actions": (
        "recommend",
        "action",
        "next_step",
        "decision",
        "follow_up",
        "plan",
    ),
}


def resolve_depth_profile(
    detail_level: str,
    settings: Settings | None = None,
) -> DepthProfile:
    """Resolve and validate the generation depth profile without silent fallback."""
    profile = DEPTH_PROFILES.get(detail_level)  # type: ignore[arg-type]
    if profile is None:
        raise GenerationError(
            "invalid_detail_level",
            f"Unsupported detail_level: {detail_level!r}.",
            status_code=422,
        )
    if settings is None:
        return profile
    bounded_max_tokens = max(
        128,
        min(profile.max_tokens, settings.generation_max_total_tokens),
    )
    return DepthProfile(
        detail_level=profile.detail_level,
        min_words=profile.min_words,
        max_words=profile.max_words,
        max_section_items=max(
            1,
            min(profile.max_section_items, settings.generation_max_knowledge_items),
        ),
        evidence_budget_chars=max(500, profile.evidence_budget_chars),
        max_tokens=bounded_max_tokens,
        guidance=profile.guidance,
    )


def relevant_content_requirements(
    requested: list[str],
    plan_section: PlanSection,
) -> list[str]:
    """Return requested content requirements relevant to this section."""
    if not requested:
        return []
    haystack = " ".join(
        [
            plan_section.section_id,
            plan_section.title,
            plan_section.description,
            *plan_section.required_content,
            *plan_section.expected_content_types,
        ]
    ).lower()
    matched: list[str] = []
    for req in requested:
        keywords = _REQUIREMENT_KEYWORDS.get(req, ())  # type: ignore[arg-type]
        if any(keyword in haystack for keyword in keywords):
            matched.append(req)
    return matched


def content_requirement_guidance_for(requirements: list[str]) -> dict[str, str]:
    """Return concise prompt guidance keyed by requirement identifier."""
    out: dict[str, str] = {}
    for req in requirements:
        text = CONTENT_REQUIREMENT_GUIDANCE.get(req)  # type: ignore[arg-type]
        if text:
            out[req] = text
    return out


def validate_content_requirements_coverage(
    block_types: set[str],
    combined_text_lower: str,
    requested: list[str],
) -> list[str]:
    """Return requested content requirements that appear unrepresented in output."""
    missing: list[str] = []
    for req in requested:
        if req == "tables" and "table" not in block_types:
            missing.append(req)
        elif req == "comparisons" and "table" not in block_types and not any(
            token in combined_text_lower for token in ("compare", "versus", "vs.", "tradeoff")
        ):
            missing.append(req)
        elif req == "step_by_step_instructions" and "numbered_list" not in block_types:
            missing.append(req)
        elif req == "checklists" and not ({"bullet_list", "numbered_list"} & block_types):
            missing.append(req)
        elif req == "key_takeaways" and not any(
            token in combined_text_lower for token in ("takeaway", "summary", "key point")
        ):
            missing.append(req)
        elif req == "important_definitions" and not any(
            token in combined_text_lower for token in ("definition", "defined as", "means ", ":")
        ):
            missing.append(req)
        elif req == "faqs" and "?" not in combined_text_lower:
            missing.append(req)
        elif req == "exercises_and_questions" and "?" not in combined_text_lower and not any(
            token in combined_text_lower for token in ("exercise", "practice", "question")
        ):
            missing.append(req)
        elif req == "recommendations_and_actions" and not any(
            token in combined_text_lower for token in ("recommend", "action", "next step")
        ):
            missing.append(req)
    return missing
