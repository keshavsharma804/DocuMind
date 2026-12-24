"""Pytest runner for the reusable Phase 8E evaluation harness."""

from __future__ import annotations

from app.generation.phase8_evaluation import PHASE_8E_SCENARIOS, run_phase_8e_evaluation


async def test_phase_8e_evaluation_all_10_scenarios_pass() -> None:
    report = await run_phase_8e_evaluation()
    assert report.scenarios_total == 10
    assert report.scenarios_total == len(PHASE_8E_SCENARIOS)
    assert report.scenarios_passed == 10
    assert report.all_passed is True
    assert report.human_reviewed is False
    for item in report.results:
        assert item.passed is True, f"{item.scenario_id}: {item.issues}"
        assert item.instruction_adherence_ok is True
        assert item.depth_profile_ok is True
        assert item.instruction_separation_ok is True
        assert item.custom_structure_ok is True
        assert item.preservation_ok is True
