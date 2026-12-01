from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from pydantic import ValidationError

from passage.contracts.analysis import AnalysisBundle, DependencyProof
from passage.contracts.common import Confidence
from passage.contracts.geometry import MotionPlanningResult
from passage.contracts.snapshot import ProjectSnapshot
from passage.contracts.world import Project, ProjectCreate
from scripts.export_contracts import SCHEMA_PATH, contract_models, render


def test_golden_examples_validate_and_round_trip(golden):
    import json

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    models = contract_models()
    for name, example in golden.items():
        model = models[name].model_validate(example)
        assert models[name].model_validate_json(model.model_dump_json()) == model, name

        validator = Draft202012Validator(
            {**schema, "$ref": f"#/$defs/{name}"}, format_checker=FormatChecker()
        )
        validator.validate(model.model_dump(mode="json"))


def test_committed_contract_files_match_models():
    for path, expected in render().items():
        assert Path(path).read_text(encoding="utf-8") == expected, path


def test_normalizes_to_utc_and_rejects_naive_times(golden):
    data = deepcopy(golden["Project"])
    data["created_at"] = "2026-12-01T15:00:00+05:30"
    assert Project.model_validate(data).model_dump(mode="json")["created_at"] == "2026-12-01T09:30:00Z"
    data["created_at"] = "2026-12-01T15:00:00"
    with pytest.raises(ValidationError, match="timezone"):
        Project.model_validate(data)


def test_model_rejects_wrong_schema_version_timezone_and_blank_name():
    for value in ({"schema_version": "2.0"}, {"timezone": "IST"}, {"name": "   "}):
        with pytest.raises(ValidationError):
            ProjectCreate.model_validate({"name": "Atlas", **value})


def test_rejects_cross_project_and_future_snapshot_records(golden):
    data = deepcopy(golden["ProjectSnapshot"])
    data["entities"] = [deepcopy(golden["CanonicalEntity"])]
    data["entities"][0]["project_id"] = str(uuid4())
    with pytest.raises(ValidationError, match="foreign or future"):
        ProjectSnapshot.model_validate(data)
    data["entities"][0]["project_id"] = data["project_id"]
    data["entities"][0]["world_version"] = data["world_version"] + 1
    with pytest.raises(ValidationError, match="foreign or future"):
        ProjectSnapshot.model_validate(data)


def test_actions_require_evidence_and_human_review(golden):
    motion = {**golden["MotionPlanningResult"], "status": "FEASIBLE_IN_MODEL"}
    with pytest.raises(ValidationError, match="trajectory and evidence"):
        MotionPlanningResult.model_validate(motion)
    motion["status"] = "BLOCKED_IN_MODEL"
    with pytest.raises(ValidationError, match="coverage domain"):
        MotionPlanningResult.model_validate(motion)
    with pytest.raises(ValidationError, match="before and after"):
        DependencyProof.model_validate({**golden["DependencyProof"], "status": "MODEL_VERIFIED"})
    with pytest.raises(ValidationError, match="evidence and confidence"):
        AnalysisBundle.model_validate({**golden["AnalysisBundle"], "findings": [str(uuid4())]})
    with pytest.raises(ValidationError):
        Confidence.model_validate({**golden["Confidence"], "calibrated_probability": True})
