import pytest

from eval import run_evals
from eval.scenarios import SCENARIOS
from eval.scoring import EvalScore, HarnessReport


def test_eval_score_and_harness_report_metrics():
    empty = EvalScore(scenario_name="Empty")
    assert empty.overall_pass is True
    assert empty.pass_rate == 0.0

    passing = EvalScore(
        scenario_name="Pass",
        assertions_passed=4,
        assertions_failed=0,
    )
    failing = EvalScore(
        scenario_name="Fail",
        assertions_passed=3,
        assertions_failed=1,
        failure_tags=["memory_miss", "memory_miss"],
    )
    assert failing.overall_pass is False
    assert failing.pass_rate == 75.0
    assert failing.to_dict()["assertions"] == "3/4"

    report = HarnessReport(scores=[passing, failing])
    assert report.total_assertions == 8
    assert report.scenarios_passed == 1
    assert report.overall_pass_rate == pytest.approx(87.5)
    assert report.failure_tag_summary() == {"memory_miss": 2}


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s["name"] for s in SCENARIOS])
def test_eval_scenario_passes_in_isolated_db(tmp_path, monkeypatch, scenario):
    monkeypatch.setattr(run_evals, "EVAL_DB", str(tmp_path / "eval.sqlite"))

    score = run_evals.run_scenario(scenario)

    assert score.overall_pass is True, score.details
    assert score.assertions_passed > 0
    assert score.assertions_failed == 0
    assert score.failure_tags == []
