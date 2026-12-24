from app.planning.evaluation import run_evaluation

REQUIRED_SCENARIOS = {
    "prd_from_prompt",
    "architecture_document_from_multiple_pdfs",
    "technical_documentation_from_repo_and_openapi",
    "transform_existing_document",
    "combine_overlapping_sources",
    "conflicting_sources",
    "insufficient_information",
    "explicit_architecture_diagram",
    "automatic_diagram_suggestions",
    "ambiguous_request",
}


async def test_deterministic_evaluation_suite_passes_all_metrics():
    report = await run_evaluation()
    scenario_ids = {result.scenario_id for result in report.scenarios}
    assert REQUIRED_SCENARIOS.issubset(scenario_ids)
    assert len(report.scenarios) == 11
    assert report.metrics.scenarios_total == 11
    assert report.metrics.scenarios_passed == 11, report.model_dump_json(indent=2)
    assert report.metrics.all_passed is True
    assert report.metrics.task_accuracy == 1.0
    assert report.metrics.document_type_accuracy == 1.0
    assert report.metrics.required_section_coverage == 1.0
    assert report.metrics.source_reference_correctness == 1.0
    assert report.metrics.missing_info_detection == 1.0
    assert report.metrics.assumption_correctness == 1.0
    assert report.metrics.schema_validity == 1.0
    assert report.metrics.repeatability == 1.0
    for result in report.scenarios:
        assert result.passed is True, (result.scenario_id, result.details)


async def test_evaluation_report_is_repeatable():
    first = await run_evaluation()
    second = await run_evaluation()
    assert first.model_dump(mode="json") == second.model_dump(mode="json")
