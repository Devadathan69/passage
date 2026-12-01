from typing import get_type_hints

import pytest

from passage.contracts.snapshot import AnalysisScope
from passage.intelligence.bim import parse_ifc
from passage.intelligence.constraints import detect_anomalies
from passage.intelligence.graph import build_graph
from passage.intelligence.pipeline import run_analysis
from passage.intelligence.proofs import discover_dependencies
from passage.intelligence.recovery import evaluate_recovery
from passage.intelligence.spatial import find_access_windows, plan_move
from passage.intelligence.temporal import analyze_impact
from passage.intelligence.vision import calibrate_observation

INTERFACES = [
    (parse_ifc, "IfcImportInput", "GeometryImportResult"),
    (calibrate_observation, "CaptureInput", "ObservationProposal"),
    (build_graph, "ProjectSnapshot", "GraphProjection"),
    (plan_move, "MotionPlanningInput", "MotionPlanningResult"),
    (find_access_windows, "AccessWindowInput", "AccessWindowResult"),
    (discover_dependencies, "DependencyDiscoveryInput", "DependencyDiscoveryResult"),
    (detect_anomalies, "ConstraintCheckInput", "ConstraintCheckResult"),
    (analyze_impact, "ImpactAnalysisInput", "ImpactAnalysisResult"),
    (evaluate_recovery, "RecoveryInput", "RecoveryResult"),
    (run_analysis, "ProjectSnapshot", "AnalysisBundle"),
]


@pytest.mark.parametrize(("engine", "input_name", "output_name"), INTERFACES)
def test_engine_returns_typed_result_for_incomplete_golden_input(
    engine, input_name, output_name, golden
):
    signature = get_type_hints(engine)
    assert signature["return"].__name__ == output_name
    model = signature.get("input", signature.get("snapshot"))
    assert model.__name__ == input_name
    payload = model.model_validate(golden[input_name])
    args = [payload]
    if engine is run_analysis:
        args.append(AnalysisScope.model_validate(golden["AnalysisScope"]))
    result = engine(*args)
    assert isinstance(result, signature["return"])
    assert (result.project_id, result.world_version) == (payload.project_id, payload.world_version)
    if engine is plan_move:
        assert result.status == "INCONCLUSIVE" and not result.poses
    if engine is discover_dependencies:
        assert not result.proofs
    if engine is calibrate_observation:
        assert result.footprint is None and result.review_status == "REVIEW_REQUIRED"
