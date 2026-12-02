"""Tools backed by the same versioned application workflows as REST."""

import logging
from collections.abc import Callable
from time import perf_counter
from typing import TypeVar
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import JsonValue, ValidationError
from sqlalchemy.exc import DBAPIError, TimeoutError

from passage.application.commands import (
    AnalysisCommand,
    CaptureCommand,
    ImportCommand,
    ScenarioCommand,
    ScenarioRunCommand,
)
from passage.application.errors import PassageError, unavailable
from passage.application.jobs import evaluate_scenarios, load_scenarios, run_bundle
from passage.application.queries import evidence_for, projected_snapshot, save_bundle, trace_for
from passage.application.workflow import Principal, Workflow, invalid, safe_validation
from passage.contracts.analysis import (
    AccessWindowInput,
    AccessWindowResult,
    AnalysisBundle,
    ConstraintCheckResult,
    DependencyDiscoveryResult,
    ImpactAnalysisResult,
    RecoveryResult,
    RecoveryScenario,
)
from passage.contracts.common import ErrorResponse, WorldVersion
from passage.contracts.geometry import MotionPlanningResult, ObservationProposal
from passage.contracts.jobs import JobStatus
from passage.contracts.mcp import (
    AccessWindowsRequest,
    AnalysisToolRequest,
    AnalyzeImpactRequest,
    BuildTwinRequest,
    EvidenceLookup,
    GetEvidenceRequest,
    GetJobStatusRequest,
    MoveInRequest,
    OptimizeRecoveryRequest,
    QueryTwinRequest,
    RootCauseTrace,
    ScenarioEvaluation,
    SimulateChangeRequest,
    TraceRootCauseRequest,
    UpdateObservationRequest,
)
from passage.contracts.snapshot import ProjectSnapshot

logger = logging.getLogger("passage.mcp")
T = TypeVar("T")
READ = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
COMPUTE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)


def movement(snapshot: ProjectSnapshot, equipment_id: UUID):
    selected = [item for item in snapshot.movements if item.equipment_id == equipment_id]
    if len(selected) != 1:
        raise invalid("The selected equipment needs one mapped movement.", snapshot.project_id)
    return selected[0]


def register_tools(server: FastMCP, workflow: Workflow, principal: Callable[[], Principal]) -> None:
    def call(project_id: UUID, operation: str, run: Callable[[], T]) -> T | ErrorResponse:
        start = perf_counter()
        try:
            result = run()
            with workflow.project(project_id, principal()) as store:
                store.audit(
                    project_id, "MCP_" + operation, principal=principal(),
                    world_version=getattr(result, "world_version", None),
                    duration_ms=(perf_counter() - start) * 1000,
                )
            return result
        except PassageError as error:
            return error.response
        except ValidationError as error:
            return safe_validation(error, project_id).response
        except (DBAPIError, TimeoutError, OSError):
            return unavailable().response
        except (ValueError, KeyError):
            return invalid("The input cannot be resolved for this project version.", project_id).response
        except Exception as error:
            logger.error("unexpected_tool_error", extra={"fields": {"type": type(error).__name__}})
            return ErrorResponse(code="INTERNAL_ERROR", message="The tool could not be completed.")

    def snapshot(project_id: UUID, version: int | None = None) -> ProjectSnapshot:
        with workflow.project(project_id, principal()) as store:
            return store.snapshot(project_id, version)

    def analysis(request: AnalysisToolRequest) -> AnalysisBundle:
        with workflow.project(request.project_id, principal(), write=True) as store:
            source = store.snapshot(request.project_id, request.world_version)
        result = run_bundle(source, AnalysisCommand(
            expected_world_version=source.world_version, effective_at=request.effective_at,
            entity_ids=request.entity_ids,
        ))
        with workflow.project(request.project_id, principal(), write=True) as store:
            return save_bundle(store, result)

    @server.tool(annotations=COMPUTE)
    def build_twin(
        request: BuildTwinRequest, options: dict[str, JsonValue] | None = None,
        idempotency_key: str | None = None, expected_world_version: WorldVersion | None = None,
    ) -> JobStatus | ErrorResponse:
        """Queue an import of registered evidence and poll the returned job."""
        def run() -> JobStatus:
            with workflow.project(request.project_id, principal(), write=True) as store:
                current = store.get_project(request.project_id).world_version
                prior = store.job_for_key(request.project_id, "IMPORT:" + idempotency_key) if idempotency_key else None
            version = expected_world_version if expected_world_version is not None else (
                prior.world_version if prior else current
            )
            import_options = dict(options or {})
            if request.storey_global_id:
                import_options["storey_global_id"] = request.storey_global_id
            return workflow.queue(request.project_id, principal(), "IMPORT", ImportCommand(
                expected_world_version=version, artifact_ids=request.artifact_ids,
                options=import_options, idempotency_key=idempotency_key,
            ))
        return call(request.project_id, "BUILD_TWIN", run)

    @server.tool(annotations=READ)
    def query_twin_at_time(request: QueryTwinRequest) -> ProjectSnapshot | ErrorResponse:
        """Read a pinned project snapshot and project its geometry at a given time."""
        return call(request.project_id, "QUERY_TWIN", lambda: projected_snapshot(
            snapshot(request.project_id, request.world_version), request.effective_at,
        ))

    @server.tool(annotations=COMPUTE)
    def update_observation(request: UpdateObservationRequest) -> ObservationProposal | ErrorResponse:
        """Create a reviewable proposal from a registered object-only photo."""
        def run() -> ObservationProposal:
            return workflow.capture(request.project_id, principal(), CaptureCommand(
                expected_version=request.world_version, artifact_id=request.artifact_id,
                observed_at=request.observed_at, calibration_markers=request.calibration_markers,
                entity_hints=request.entity_hints,
            ))
        return call(request.project_id, "UPDATE_OBSERVATION", run)

    @server.tool(annotations=READ)
    def assess_move_in(request: MoveInRequest) -> MotionPlanningResult | ErrorResponse:
        """Check the full equipment envelope and movement path against modeled geometry."""
        from passage.intelligence.spatial import plan_move
        from passage.intelligence.spatial.state import motion_input

        def run() -> MotionPlanningResult:
            source = snapshot(request.project_id, request.world_version)
            move = movement(source, request.equipment_id)
            arguments = motion_input(source, move, request.effective_at, start=request.start, target=request.target)
            if arguments.vertical_limit_m is not None and request.vertical_limit_m is not None:
                arguments = arguments.model_copy(update={
                    "vertical_limit_m": min(arguments.vertical_limit_m, request.vertical_limit_m),
                })
            return plan_move(arguments)
        return call(request.project_id, "ASSESS_MOVE_IN", run)

    @server.tool(annotations=READ)
    def find_access_windows(request: AccessWindowsRequest) -> AccessWindowResult | ErrorResponse:
        """Find feasible intervals for the full duration of an equipment move."""
        from passage.intelligence.spatial import find_access_windows as calculate
        from passage.intelligence.temporal import arrival_for

        def run() -> AccessWindowResult:
            source = snapshot(request.project_id, request.world_version)
            return calculate(AccessWindowInput(
                project_id=source.project_id, world_version=source.world_version, snapshot=source,
                equipment_id=request.equipment_id, horizon=request.horizon, duration_s=request.duration_s,
                start=request.start, target=request.target,
                earliest_arrival=arrival_for(source, request.equipment_id),
            ))
        return call(request.project_id, "ACCESS_WINDOWS", run)

    @server.tool(annotations=COMPUTE)
    def discover_dependencies(request: AnalysisToolRequest) -> DependencyDiscoveryResult | ErrorResponse:
        """Discover and record versioned evidence-backed dependencies."""
        def run() -> DependencyDiscoveryResult:
            result = analysis(request).discovery
            if result is None:
                raise invalid("No dependency result is available.", request.project_id)
            return result
        return call(request.project_id, "DISCOVER_DEPENDENCIES", run)

    @server.tool(annotations=COMPUTE)
    def detect_anomalies(request: AnalysisToolRequest) -> ConstraintCheckResult | ErrorResponse:
        """Return modeled findings from the recorded reasoning pipeline."""
        def run() -> ConstraintCheckResult:
            result = analysis(request)
            return ConstraintCheckResult(
                project_id=result.project_id, world_version=result.world_version, status=result.status,
                findings=result.finding_records, limitations=result.limitations,
            )
        return call(request.project_id, "DETECT_ANOMALIES", run)

    @server.tool(annotations=READ)
    def trace_root_cause(request: TraceRootCauseRequest) -> RootCauseTrace | ErrorResponse:
        """Trace a recorded finding to source evidence and supported relationships."""
        def run() -> RootCauseTrace:
            with workflow.project(request.project_id, principal()) as store:
                return trace_for(store, request.project_id, request.finding_id)
        return call(request.project_id, "TRACE_ROOT_CAUSE", run)

    @server.tool(annotations=COMPUTE)
    def analyze_impact(request: AnalyzeImpactRequest) -> ImpactAnalysisResult | ErrorResponse:
        """Evaluate impact on the selected version and optional hypothetical changes."""
        def run() -> ImpactAnalysisResult:
            source = snapshot(request.project_id, request.world_version)
            if request.scenario_id and request.changes:
                raise invalid("Use either a saved scenario or inline changes.", request.project_id)
            changes = request.changes
            if request.scenario_id:
                with workflow.project(request.project_id, principal()) as store:
                    scenario = RecoveryScenario.model_validate(
                        store.record(request.project_id, "scenario", request.scenario_id).payload
                    )
                if scenario.parent_version != source.world_version:
                    raise invalid("Scenario and analysis versions must match.", request.project_id)
                changes = scenario.changes
            if changes:
                from passage.intelligence.temporal import changed_snapshot

                result = run_bundle(changed_snapshot(source, changes), AnalysisCommand(
                    expected_world_version=source.world_version, effective_at=request.effective_at,
                    entity_ids=request.entity_ids,
                )).impact
            else:
                result = analysis(request).impact
            if result is None:
                raise invalid("No impact result is available.", request.project_id)
            return result
        return call(request.project_id, "ANALYZE_IMPACT", run)

    @server.tool(annotations=COMPUTE)
    def simulate_change(request: SimulateChangeRequest) -> ScenarioEvaluation | ErrorResponse:
        """Persist and evaluate an isolated change proposal without editing the project plan."""
        from passage.intelligence.spatial import plan_move
        from passage.intelligence.spatial.state import motion_input
        from passage.intelligence.temporal import changed_snapshot

        def run() -> ScenarioEvaluation:
            with workflow.project(request.project_id, principal(), write=True) as store:
                source = store.snapshot(request.project_id, request.parent_version)
            branch = changed_snapshot(source, request.changes)
            analysis_result = run_bundle(branch)
            routes = []
            limits = [*analysis_result.limitations, "Route checks apply at each projected start."]
            if analysis_result.impact:
                starts = {item.activity_id: item.projected_start for item in analysis_result.impact.schedule}
                for move in branch.movements:
                    when = starts.get(move.activity_id)
                    if when is None:
                        continue
                    try:
                        routes.append(plan_move(motion_input(branch, move, when)))
                    except ValueError:
                        limits.append("Some alternative movements lack sufficient modeling coverage.")
            scenario = workflow.create_scenario(request.project_id, principal(), ScenarioCommand(
                parent_version=request.parent_version, changes=request.changes,
            ))
            result = ScenarioEvaluation(
                project_id=request.project_id, world_version=request.parent_version, scenario=scenario,
                route_results=routes, schedule_result=analysis_result.impact, limitations=limits,
            )
            with workflow.project(request.project_id, principal(), write=True) as store:
                store.put_record(request.project_id, request.parent_version, "simulation", scenario.scenario_id,
                                 result.model_dump(mode="json"))
            return result
        return call(request.project_id, "SIMULATE_CHANGE", run)

    @server.tool(annotations=COMPUTE)
    def optimize_recovery(request: OptimizeRecoveryRequest) -> RecoveryResult | ErrorResponse:
        """Verify saved candidates against supplied, evidence-backed permission windows."""
        def run() -> RecoveryResult:
            with workflow.project(request.project_id, principal(), write=True) as store:
                scenario = RecoveryScenario.model_validate(
                    store.record(request.project_id, "scenario", request.scenario_id).payload
                )
                source = store.snapshot(request.project_id, scenario.parent_version)
                options = ScenarioRunCommand.model_validate({
                    "expected_version": source.world_version, "allowed_actions": request.allowed_actions,
                    "objective": request.objective, "candidate_ids": request.constraints.get("candidate_ids", []),
                    "permitted_windows": request.constraints.get("permitted_windows", []),
                })
                candidates = load_scenarios(store, request.project_id, request.scenario_id, options)
            result = evaluate_scenarios(
                source, candidates, options,
                constraints=sorted(set(request.constraints) - {"candidate_ids", "permitted_windows"}),
            )
            with workflow.project(request.project_id, principal(), write=True) as store:
                store.put_record(request.project_id, source.world_version, "recovery", request.scenario_id,
                                 result.model_dump(mode="json"), replace=True)
            return result
        return call(request.project_id, "OPTIMIZE_RECOVERY", run)

    @server.tool(annotations=READ)
    def get_evidence(request: GetEvidenceRequest) -> EvidenceLookup | ErrorResponse:
        """Retrieve an authorized source locator or dependency proof."""
        def run() -> EvidenceLookup:
            with workflow.project(request.project_id, principal()) as store:
                return evidence_for(store, request.project_id, request.reference_id, request.kind)
        return call(request.project_id, "GET_EVIDENCE", run)

    @server.tool(annotations=READ)
    def get_job_status(request: GetJobStatusRequest) -> JobStatus | ErrorResponse:
        """Retrieve a persisted job and its result reference."""
        return call(request.project_id, "GET_JOB_STATUS", lambda: workflow.job(
            principal(), request.job_id, request.project_id,
        ))
