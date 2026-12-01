"""Regressions for independent scoring and the schedule-only comparison."""

import json

import pytest

from benchmarks.blind import predict, score
from benchmarks.run import case
from benchmarks.schedule import compare


def test_sealed_predictions_cannot_be_scored_against_different_inputs(tmp_path):
    inputs = tmp_path / "cases.json"
    data = case(1.5, (2, 1.2, 0.1))
    inputs.write_text(
        json.dumps([{"case_id": "a", "kind": "move", "input": data.model_dump(mode="json")}])
    )
    run = predict(inputs)
    key = {"input_sha256": run["input_sha256"], "expected": {"a": {"status": "FEASIBLE_IN_MODEL"}}}
    assert score(run, key)["matched"] == 1
    with pytest.raises(ValueError, match="different input"):
        score(run, {**key, "input_sha256": "wrong"})
    assert score(run, {**key, "expected": {"a": {"status": "BLOCKED_IN_MODEL"}}})["matched"] == 0
    with pytest.raises(ValueError, match="every|Every"):
        score(run, {**key, "expected": {"other": {}}})


def test_same_revised_data_separates_cpm_from_geometry_conditioned_schedule():
    original, revised = compare()["cases"]
    assert original["schedule_only"]["finish_utc"] == original["geometry_conditioned"]["finish_utc"]
    assert revised["schedule_only"]["status"] == "FEASIBLE_IN_MODEL"
    assert revised["schedule_only"]["finish_utc"] == "2026-12-23T18:30:00+00:00"
    assert revised["geometry_conditioned"]["status"] == "INFEASIBLE_IN_MODEL"
    assert revised["geometry_conditioned"]["finish_utc"] is None
