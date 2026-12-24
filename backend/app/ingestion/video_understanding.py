"""Phase 10C deterministic chapter segmentation, knowledge extraction & visual-gap detection.

Transforms Phase 10B ``NormalizedTranscriptSegment`` lists into structured,
timestamp-traceable knowledge with zero new dependencies and zero DB migrations.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.ingestion.transcript_normalizer import NormalizedTranscriptSegment


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VideoTopic(_StrictModel):
    topic_id: str
    chapter_id: str
    title: str
    description: str
    start_ms: int | None = None
    end_ms: int | None = None
    segment_ids: list[str] = Field(default_factory=list)


class VideoChapter(_StrictModel):
    chapter_id: str
    title: str
    description: str
    start_ms: int | None = None
    end_ms: int | None = None
    segment_ids: list[str] = Field(default_factory=list)
    topic_ids: list[str] = Field(default_factory=list)


class ExtractedConcept(_StrictModel):
    name: str
    explanation: str
    start_ms: int | None = None
    end_ms: int | None = None
    segment_ids: list[str] = Field(default_factory=list)


class ExtractedDefinition(_StrictModel):
    term: str
    definition: str
    start_ms: int | None = None
    segment_ids: list[str] = Field(default_factory=list)


class ExtractedExample(_StrictModel):
    description: str
    hypothetical: bool = False
    start_ms: int | None = None
    segment_ids: list[str] = Field(default_factory=list)


class ExtractedRelationship(_StrictModel):
    source_term: str
    target_term: str
    relation: Literal[
        "depends_on",
        "is_part_of",
        "leads_to",
        "contrasts_with",
        "is_example_of",
        "is_used_by",
    ]
    start_ms: int | None = None
    segment_ids: list[str] = Field(default_factory=list)


class ExtractedTakeaway(_StrictModel):
    text: str
    kind: Literal["principle", "recommendation", "warning", "conclusion"] = "principle"
    start_ms: int | None = None
    segment_ids: list[str] = Field(default_factory=list)


class MissingVisualReference(_StrictModel):
    ref_id: str
    ref_type: Literal["diagram", "screen", "table", "chart", "code", "highlight"]
    transcript_text: str
    timestamp_ms: int | None = None
    segment_ids: list[str] = Field(default_factory=list)
    explanation: str
    severity: Literal["low", "medium", "high"] = "medium"


class VideoKnowledgeBundle(_StrictModel):
    chapters: list[VideoChapter] = Field(default_factory=list)
    topics: list[VideoTopic] = Field(default_factory=list)
    concepts: list[ExtractedConcept] = Field(default_factory=list)
    definitions: list[ExtractedDefinition] = Field(default_factory=list)
    examples: list[ExtractedExample] = Field(default_factory=list)
    relationships: list[ExtractedRelationship] = Field(default_factory=list)
    takeaways: list[ExtractedTakeaway] = Field(default_factory=list)
    missing_visuals: list[MissingVisualReference] = Field(default_factory=list)
    visual_observations: list[dict[str, object]] = Field(default_factory=list)


_TRANSITION_RE = re.compile(
    r"^(?:now\s+let'?s|next\b|moving\s+on\b|in\s+this\s+section\b|chapter\s+\d+)",
    re.IGNORECASE,
)
_DEFINITION_RE = re.compile(
    r"\b([A-Za-z][A-Za-z0-9_\- ]{1,40}?)\s+(?:is\s+defined\s+as|means|refers\s+to)\s+([^.?!]+)",
    re.IGNORECASE,
)
_EXAMPLE_RE = re.compile(r"\b(?:for\s+example|for\s+instance|e\.g\.)\b", re.IGNORECASE)
_HYPOTHETICAL_RE = re.compile(r"\b(?:imagine|suppose|hypothetically|if\s+you)\b", re.IGNORECASE)
_RELATION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("depends_on", re.compile(r"\b([A-Za-z0-9_]+)\s+depends\s+on\s+([A-Za-z0-9_]+)", re.I)),
    ("is_part_of", re.compile(r"\b([A-Za-z0-9_]+)\s+is\s+part\s+of\s+([A-Za-z0-9_]+)", re.I)),
    ("leads_to", re.compile(r"\b([A-Za-z0-9_]+)\s+leads\s+to\s+([A-Za-z0-9_]+)", re.I)),
    (
        "contrasts_with",
        re.compile(r"\b([A-Za-z0-9_]+)\s+contrasts?\s+with\s+([A-Za-z0-9_]+)", re.I),
    ),
    ("is_used_by", re.compile(r"\b([A-Za-z0-9_]+)\s+is\s+used\s+by\s+([A-Za-z0-9_]+)", re.I)),
)
_TAKEAWAY_RE = re.compile(
    r"\b(?:key\s+takeaway|important\s+to|remember\s+that|in\s+conclusion|warning|caveat)\b",
    re.IGNORECASE,
)
_VISUAL_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "diagram",
        re.compile(r"\b(?:this|the)\s+diagram\b", re.I),
        "References a diagram not in transcript.",
    ),
    (
        "screen",
        re.compile(r"\bas\s+you\s+can\s+see(?:\s+on\s+the\s+screen)?\b", re.I),
        "References on-screen visual content.",
    ),
    (
        "table",
        re.compile(r"\bin\s+the\s+table(?:\s+above|\s+below)?\b", re.I),
        "References a table not present in transcript.",
    ),
    (
        "chart",
        re.compile(r"\b(?:this|the)\s+chart\b", re.I),
        "References a chart absent from transcript.",
    ),
    (
        "highlight",
        re.compile(r"\b(?:highlighted\s+section|red\s+box)\b", re.I),
        "References highlighted visual element.",
    ),
    (
        "code",
        re.compile(r"\bthe\s+following\s+code\b", re.I),
        "References code shown visually.",
    ),
)


def _stable_id(prefix: str, seed: str) -> str:
    return f"{prefix}_{hashlib.sha256(seed.encode('utf-8')).hexdigest()[:12]}"


def segment_chapters_and_topics(
    segments: Sequence[NormalizedTranscriptSegment],
    *,
    gap_threshold_ms: int = 15_000,
) -> tuple[list[VideoChapter], list[VideoTopic]]:
    """Group chronologically ordered segments into deterministic chapters & topics."""
    usable = [s for s in segments if s.normalized_text.strip()]
    if not usable:
        return [], []

    groups: list[list[NormalizedTranscriptSegment]] = []
    current: list[NormalizedTranscriptSegment] = [usable[0]]
    for seg in usable[1:]:
        prev = current[-1]
        is_gap = (
            prev.end_ms is not None
            and seg.start_ms is not None
            and (seg.start_ms - prev.end_ms) >= gap_threshold_ms
        )
        is_transition = bool(_TRANSITION_RE.match(seg.normalized_text))
        if (is_gap or is_transition) and len(current) >= 1:
            groups.append(current)
            current = [seg]
        else:
            current.append(seg)
    groups.append(current)

    chapters: list[VideoChapter] = []
    topics: list[VideoTopic] = []
    for idx, grp in enumerate(groups):
        seg_ids = [s.segment_id for s in grp]
        starts = [s.start_ms for s in grp if s.start_ms is not None]
        ends = [s.end_ms for s in grp if s.end_ms is not None]
        start_ms = min(starts) if starts else None
        end_ms = max(ends) if ends else None
        lead = grp[0].normalized_text.strip()
        title = (lead[:60].rstrip(".,;:") + ("…" if len(lead) > 60 else "")) or f"Chapter {idx + 1}"
        ch_id = _stable_id("ch", f"{idx}|{','.join(seg_ids)}")
        tp_id = _stable_id("tp", f"{ch_id}|{','.join(seg_ids)}")
        chapters.append(
            VideoChapter(
                chapter_id=ch_id,
                title=title,
                description=lead[:240],
                start_ms=start_ms,
                end_ms=end_ms,
                segment_ids=seg_ids,
                topic_ids=[tp_id],
            )
        )
        topics.append(
            VideoTopic(
                topic_id=tp_id,
                chapter_id=ch_id,
                title=title,
                description=lead[:240],
                start_ms=start_ms,
                end_ms=end_ms,
                segment_ids=seg_ids,
            )
        )
    return chapters, topics


def detect_missing_visuals(
    segments: Sequence[NormalizedTranscriptSegment],
) -> list[MissingVisualReference]:
    """Conservatively flag transcript references to visual content absent from text."""
    findings: list[MissingVisualReference] = []
    seen: set[str] = set()
    for seg in segments:
        text = seg.normalized_text.strip()
        if not text:
            continue
        for ref_type, pattern, explanation in _VISUAL_PATTERNS:
            if pattern.search(text):
                rid = _stable_id("mv", f"{seg.segment_id}|{ref_type}")
                if rid in seen:
                    continue
                seen.add(rid)
                findings.append(
                    MissingVisualReference(
                        ref_id=rid,
                        ref_type=ref_type,  # type: ignore[arg-type]
                        transcript_text=text[:400],
                        timestamp_ms=seg.start_ms,
                        segment_ids=[seg.segment_id],
                        explanation=explanation,
                        severity="medium",
                    )
                )
    return findings


def analyze_normalized_transcript(
    segments: Sequence[NormalizedTranscriptSegment],
) -> VideoKnowledgeBundle:
    """Extract chapters, topics, concepts, definitions, examples, relationships & visual gaps."""
    chapters, topics = segment_chapters_and_topics(segments)
    concepts: list[ExtractedConcept] = []
    definitions: list[ExtractedDefinition] = []
    examples: list[ExtractedExample] = []
    relationships: list[ExtractedRelationship] = []
    takeaways: list[ExtractedTakeaway] = []
    seen_defs: set[str] = set()

    for seg in segments:
        text = seg.normalized_text.strip()
        if not text:
            continue
        for match in _DEFINITION_RE.finditer(text):
            term = match.group(1).strip()
            defn = match.group(2).strip()
            key = term.casefold()
            if key not in seen_defs and term and defn:
                seen_defs.add(key)
                definitions.append(
                    ExtractedDefinition(
                        term=term,
                        definition=defn,
                        start_ms=seg.start_ms,
                        segment_ids=[seg.segment_id],
                    )
                )
                concepts.append(
                    ExtractedConcept(
                        name=term,
                        explanation=defn,
                        start_ms=seg.start_ms,
                        end_ms=seg.end_ms,
                        segment_ids=[seg.segment_id],
                    )
                )
        if _EXAMPLE_RE.search(text):
            examples.append(
                ExtractedExample(
                    description=text[:400],
                    hypothetical=bool(_HYPOTHETICAL_RE.search(text)),
                    start_ms=seg.start_ms,
                    segment_ids=[seg.segment_id],
                )
            )
        for rel_name, pattern in _RELATION_PATTERNS:
            for match in pattern.finditer(text):
                relationships.append(
                    ExtractedRelationship(
                        source_term=match.group(1),
                        target_term=match.group(2),
                        relation=rel_name,  # type: ignore[arg-type]
                        start_ms=seg.start_ms,
                        segment_ids=[seg.segment_id],
                    )
                )
        if _TAKEAWAY_RE.search(text):
            kind = "warning" if re.search(r"\b(?:warning|caveat)\b", text, re.I) else "principle"
            takeaways.append(
                ExtractedTakeaway(
                    text=text[:400],
                    kind=kind,  # type: ignore[arg-type]
                    start_ms=seg.start_ms,
                    segment_ids=[seg.segment_id],
                )
            )

    missing_visuals = detect_missing_visuals(segments)
    return VideoKnowledgeBundle(
        chapters=chapters,
        topics=topics,
        concepts=concepts,
        definitions=definitions,
        examples=examples,
        relationships=relationships,
        takeaways=takeaways,
        missing_visuals=missing_visuals,
    )
