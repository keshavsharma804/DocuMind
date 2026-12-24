from __future__ import annotations

from typing import Any

from app.generation.evaluation import run_evaluation

REQUIRED_SCENARIOS = {
    "prd_prompt_only",
    "architecture_single_pdf",
    "technical_design_multiple_pdfs",
    "api_docs_openapi",
    "database_design_sql",
    "technical_guide_youtube_transcript",
    "multi_source_synthesis",
    "contradictory_sources",
    "missing_technical_requirements",
    "comprehensive_architecture_evidence_refs",
}


def _stable(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _stable(item)
            for key, item in value.items()
            if key not in {"latency_ms", "average_latency_ms", "generated_at"}
        }
    if isinstance(value, list):
        return [_stable(item) for item in value]
    return value


async def test_offline_evaluation_runs_required_scenarios_and_reports_metrics():
    report = await run_evaluation()
    metrics = report.metrics
    assert metrics.scenarios_total >= 10
    assert metrics.scenarios_total == len(report.scenarios)
    assert metrics.scenarios_passed == metrics.scenarios_total
    assert metrics.all_passed is True
    assert REQUIRED_SCENARIOS.issubset({item.scenario_id for item in report.scenarios})

    bounded = metrics.bounded
    baseline = metrics.baseline
    assert bounded.scenarios_total == metrics.scenarios_total
    assert bounded.scenarios_passed == metrics.scenarios_total
    assert bounded.required_section_coverage == 1.0
    assert bounded.factual_support_rate == 1.0
    assert bounded.citation_correctness == 1.0
    assert bounded.source_coverage == 1.0
    assert bounded.duplicate_content_rate == 0.0
    assert bounded.structural_validity == 1.0
    assert bounded.schema_validity == 1.0
    assert bounded.checklist_coverage == 1.0
    assert bounded.failures_total == 0
    assert bounded.input_tokens_total > 0
    assert bounded.output_tokens_total > 0
    assert bounded.total_tokens_total == (
        bounded.input_tokens_total + bounded.output_tokens_total
    )
    assert bounded.estimated_cost_usd_total == 0.0
    assert bounded.average_latency_ms >= 0.0

    assert baseline.scenarios_total == metrics.scenarios_total
    assert baseline.scenarios_passed < bounded.scenarios_passed
    assert baseline.factual_support_rate < bounded.factual_support_rate
    assert baseline.source_coverage < bounded.source_coverage
    assert baseline.duplicate_content_rate > bounded.duplicate_content_rate
    assert baseline.checklist_coverage < bounded.checklist_coverage
    assert baseline.unsupported_claim_rate > bounded.unsupported_claim_rate
    assert baseline.failures_total > bounded.failures_total
    assert baseline.input_tokens_total > 0
    assert baseline.output_tokens_total > 0
    assert baseline.total_tokens_total == (
        baseline.input_tokens_total + baseline.output_tokens_total
    )
    assert baseline.estimated_cost_usd_total == 0.0
    assert baseline.average_latency_ms >= 0.0

    assert metrics.checklist_scenarios_total == len(report.scenarios)
    assert metrics.checklist_scenarios_human_reviewed == 0
    for scenario in report.scenarios:
        assert scenario.passed is True
        assert scenario.details == []
        assert scenario.checklist_human_reviewed is False
        assert scenario.checklist_review_note
        assert scenario.bounded_checklist
        assert len(scenario.bounded_checklist) == len(scenario.baseline_checklist)
        assert all(match.matched for match in scenario.bounded_checklist)
        run = scenario.bounded
        assert run.required_section_coverage == 1.0
        assert run.factual_support_rate == 1.0
        assert run.citation_correctness == 1.0
        assert run.source_coverage == 1.0
        assert run.structural_valid is True
        assert run.schema_valid is True
        assert run.failures == 0
        assert run.total_tokens == run.input_tokens + run.output_tokens
        assert run.latency_ms >= 0.0
        baseline_run = scenario.baseline
        assert baseline_run.total_tokens == (
            baseline_run.input_tokens + baseline_run.output_tokens
        )
        assert baseline_run.latency_ms >= 0.0

    limitations = " ".join(report.limitations).casefold()
    assert report.limitations
    assert "heuristic" in limitations
    assert "not an llm baseline" in limitations
    assert "human review" in limitations
    assert "latency" in limitations


async def test_offline_evaluation_is_repeatable_except_timing_and_timestamp():
    first = await run_evaluation()
    second = await run_evaluation()
    assert _stable(first.model_dump(mode="json")) == _stable(
        second.model_dump(mode="json")
    )
    assert first.metrics.bounded.total_tokens_total == (
        second.metrics.bounded.total_tokens_total
    )
    assert first.metrics.baseline.failures_total == (
        second.metrics.baseline.failures_total
    )
