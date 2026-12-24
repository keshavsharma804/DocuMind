"""Phase 10C closure tests: segmentation, extraction, provenance, long transcripts & 10 scenarios."""

from __future__ import annotations

import pytest
from app.ingestion.transcript_normalizer import NormalizedTranscriptSegment
from app.ingestion.video_understanding import (
    analyze_normalized_transcript,
    detect_missing_visuals,
    segment_chapters_and_topics,
)


def _seg(
    sid: str,
    text: str,
    start: int | None = None,
    end: int | None = None,
    idx: int = 0,
    ts_status: str | None = None,
) -> NormalizedTranscriptSegment:
    return NormalizedTranscriptSegment(
        source_id="src_1",
        segment_id=sid,
        original_text=text,
        normalized_text=text,
        start_ms=start,
        end_ms=end,
        speaker="Speaker",
        order_index=idx,
        timestamp_status=ts_status or ("missing" if start is None else "valid"),  # type: ignore[arg-type]
    )


def _assert_provenance_integrity(bundle, segments: list[NormalizedTranscriptSegment]) -> None:
    valid_ids = {s.segment_id for s in segments}
    valid_starts = {s.start_ms for s in segments}
    for ch in bundle.chapters:
        assert ch.segment_ids and set(ch.segment_ids).issubset(valid_ids)
        assert ch.start_ms in valid_starts or ch.start_ms is None
    for tp in bundle.topics:
        assert tp.segment_ids and set(tp.segment_ids).issubset(valid_ids)
    for c in bundle.concepts:
        assert c.segment_ids and set(c.segment_ids).issubset(valid_ids)
    for d in bundle.definitions:
        assert d.segment_ids and set(d.segment_ids).issubset(valid_ids)
    for ex in bundle.examples:
        assert ex.segment_ids and set(ex.segment_ids).issubset(valid_ids)
    for rel in bundle.relationships:
        assert rel.segment_ids and set(rel.segment_ids).issubset(valid_ids)
    for tk in bundle.takeaways:
        assert tk.segment_ids and set(tk.segment_ids).issubset(valid_ids)
    for mv in bundle.missing_visuals:
        assert mv.segment_ids and set(mv.segment_ids).issubset(valid_ids)


def test_single_topic_and_empty_transcript() -> None:
    assert segment_chapters_and_topics([]) == ([], [])
    segs = [
        _seg("s1", "Intro to vectors.", 0, 3000, 0),
        _seg("s2", "Vectors store meaning.", 3000, 6000, 1),
    ]
    chapters, topics = segment_chapters_and_topics(segs)
    assert len(chapters) == 1
    assert len(topics) == 1
    assert chapters[0].segment_ids == ["s1", "s2"]
    assert chapters[0].start_ms == 0
    assert chapters[0].end_ms == 6000


def test_multi_chapter_transition_and_gap_boundaries_are_deterministic() -> None:
    segs = [
        _seg("s1", "Welcome to the tutorial.", 0, 4000, 0),
        _seg("s2", "Now let's examine indexing.", 4000, 9000, 1),
        _seg("s3", "Closing notes after pause.", 30000, 35000, 2),
    ]
    c1, _ = segment_chapters_and_topics(segs)
    c2, _ = segment_chapters_and_topics(segs)
    assert [c.chapter_id for c in c1] == [c.chapter_id for c in c2]
    assert len(c1) == 3


def test_definitions_examples_relationships_takeaways_and_missing_visuals() -> None:
    segs = [
        _seg("s1", "RRF is defined as Reciprocal Rank Fusion.", 0, 3000, 0),
        _seg("s2", "For example, combining BM25 and vector scores.", 3000, 6000, 1),
        _seg("s3", "Retrieval depends on Indexing and contrasts with KeywordOnly.", 6000, 9000, 2),
        _seg("s4", "Key takeaway: remember to measure recall.", 9000, 12000, 3),
        _seg("s5", "As you can see on the screen, look at the diagram.", 12000, 15000, 4),
    ]
    bundle = analyze_normalized_transcript(segs)
    _assert_provenance_integrity(bundle, segs)
    assert any(d.term == "RRF" for d in bundle.definitions)
    assert any(c.name == "RRF" for c in bundle.concepts)
    assert len(bundle.examples) == 1
    relations = {(r.source_term, r.relation, r.target_term) for r in bundle.relationships}
    assert ("Retrieval", "depends_on", "Indexing") in relations
    assert len(bundle.takeaways) == 1
    assert len(bundle.missing_visuals) >= 2
    assert {m.ref_type for m in bundle.missing_visuals}.issuperset({"screen", "diagram"})


def test_long_transcript_full_coverage_and_no_duplicates() -> None:
    segs: list[NormalizedTranscriptSegment] = []
    t = 0
    for ch_idx in range(4):
        prefix = f"Chapter {ch_idx + 1}: topic overview." if ch_idx > 0 else "Intro overview."
        segs.append(_seg(f"s_{ch_idx}_0", prefix, t, t + 5000, len(segs)))
        t += 5000
        for j in range(1, 6):
            segs.append(
                _seg(f"s_{ch_idx}_{j}", f"Detail {j} for section {ch_idx + 1}.", t, t + 5000, len(segs))
            )
            t += 5000

    bundle = analyze_normalized_transcript(segs)
    _assert_provenance_integrity(bundle, segs)
    assigned = [sid for ch in bundle.chapters for sid in ch.segment_ids]
    assert assigned == [s.segment_id for s in segs]
    assert len(assigned) == len(set(assigned))
    assert len(bundle.chapters) == 4


def test_missing_timestamps_not_fabricated() -> None:
    segs = [_seg("s1", "No timestamps here.", None, None, 0)]
    bundle = analyze_normalized_transcript(segs)
    _assert_provenance_integrity(bundle, segs)
    assert bundle.chapters[0].start_ms is None
    assert bundle.chapters[0].end_ms is None
    assert detect_missing_visuals(segs) == []


@pytest.mark.parametrize(
    ("scenario_id", "text"),
    [
        ("01_single_topic", "Vectors encode semantic meaning for search."),
        ("02_transition", "Now let's review query rewriting."),
        ("03_definition", "BM25 means Best Match 25 lexical ranking."),
        ("04_example", "For example, hybrid search blends dense and sparse hits."),
        ("05_dependency", "Ranking depends on Retrieval."),
        ("06_contrast", "Hybrid contrasts with Lexical."),
        ("07_takeaway", "Key takeaway: keep original transcripts immutable."),
        ("08_warning", "Warning: never invent missing timestamps."),
        ("09_missing_diagram", "Look at the diagram for the pipeline."),
        ("10_missing_table", "In the table above we compare latency."),
    ],
)
def test_phase10c_10_deterministic_scenarios(scenario_id: str, text: str) -> None:
    segs = [_seg(f"seg_{scenario_id}", text, 0, 4000, 0)]
    bundle = analyze_normalized_transcript(segs)
    _assert_provenance_integrity(bundle, segs)
    assert len(bundle.chapters) == 1
