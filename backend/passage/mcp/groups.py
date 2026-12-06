"""Tools backed by the same versioned application workflows as REST."""

import json
import logging
from collections.abc import Callable
from time import perf_counter
from typing import TypeVar
from uuid import UUID, uuid5

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field, JsonValue, ValidationError
from sqlalchemy.exc import DBAPIError, TimeoutError
from starlette.concurrency import run_in_threadpool

from passage.application.commands import (
    AnalysisCommand,
    CaptureCommand,
    DocumentRole,
    ImportCommand,
    ScenarioRunCommand,
)
from passage.application.datasets import DatasetImport, graph_slice, queue_dataset
from passage.application.errors import PassageError, unavailable
from passage.application.jobs import (
    evaluate_scenarios,
    load_scenarios,
    prepare_analysis,
    run_bundle,
)
from passage.application.queries import (
    evidence_for,
    projected_snapshot,
    proof_for,
    save_bundle,
    trace_for,
)
from passage.application.verification import result_for, save_recovery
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
from passage.contracts.common import ErrorResponse, Versioned, WorldVersion
from passage.contracts.geometry import MotionPlanningResult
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

from .investigation import InvestigationResultsRequest, RecordedInvestigationResult
from .scope import scoped_snapshot
from .verification import register_verification

logger = logging.getLogger("passage.mcp")
T = TypeVar("T")
READ = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
COMPUTE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)


class DatasetGraphRequest(Versioned):
    project_id: UUID
    dataset_id: UUID
    source_id: UUID
    query: str = Field(default="", max_length=200)
    node_id: str | None = Field(default=None, max_length=200)
    limit: int = Field(default=50, ge=1, le=200)


def movement(snapshot: ProjectSnapshot, equipment_id: UUID):
    selected = [item for item in snapshot.movements if item.equipment_id == equipment_id]
    if len(selected) != 1:
        raise invalid("The selected equipment needs one mapped movement.", snapshot.project_id)
    return selected[0]


def register_tools(server: FastMCP, workflow: Workflow, principal: Callable[[], Principal]) -> None:
    def invoke(project_id: UUID, operation: str, run: Callable[[], T]) -> T | ErrorResponse:
        start = perf_counter()
        try:
            result = run()
            try:
                with workflow.project(project_id, principal()) as store:
                    store.audit(
                        project_id, "MCP_" + operation, principal=principal(),
                        world_version=getattr(result, "world_version", None),
                        duration_ms=(perf_counter() - start) * 1000,
                    )
            except (DBAPIError, TimeoutError, PassageError):
                logger.warning("tool_access_audit_unavailable", extra={"fields": {"operation": operation}})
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

    async def call(project_id: UUID, operation: str, run: Callable[[], T]) -> T | ErrorResponse:
        return await run_in_threadpool(invoke, project_id, operation, run)

    register_verification(server, workflow, principal, call)

    def snapshot(project_id: UUID, version: int | None = None) -> ProjectSnapshot:
        with workflow.project(project_id, principal()) as store:
            return store.snapshot(project_id, version)

    def analysis(request: AnalysisToolRequest) -> AnalysisBundle:
        with workflow.project(request.project_id, principal(), write=True) as store:
            source = store.snapshot(request.project_id, request.world_version)
        prepared = prepare_analysis(workflow, source, AnalysisCommand(
            expected_world_version=source.world_version, effective_at=request.effective_at,
            entity_ids=request.entity_ids,
        ))
        with workflow.project(request.project_id, principal(), write=True) as store:
            return save_bundle(store, prepared.analysis, prepared.checks)

    @server.tool(annotations=COMPUTE)
    async def build_twin(
        request: BuildTwinRequest, options: dict[str, JsonValue] | None = None,
        idempotency_key: str | None = None, expected_world_version: WorldVersion | None = None,
        document_roles: dict[UUID, DocumentRole] | None = None,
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
                document_roles=document_roles or {},
            ))
        return await call(request.project_id, "BUILD_TWIN", run)

    @server.tool(annotations=COMPUTE)
    async def import_dataset(project_id: UUID, request: DatasetImport) -> JobStatus | ErrorResponse:
        """Classify registered files and queue evidence, model and graph builds for a dataset."""
        return await call(project_id, "IMPORT_DATASET", lambda: queue_dataset(workflow, project_id, principal(), request))

    @server.tool(annotations=READ)
    async def get_dataset_graph(request: DatasetGraphRequest) -> dict | ErrorResponse:
        """Read a source graph slice with original relationship locators and candidate cross-file links."""
        def run() -> dict:
            with workflow.project(request.project_id, principal()) as store:
                return graph_slice(store, request.project_id, request.dataset_id, request.source_id,
                                   request.query, request.node_id, request.limit)
        return await call(request.project_id, "GET_DATASET_GRAPH", run)

    @server.tool(annotations=READ)
    async def query_twin_at_time(request: QueryTwinRequest) -> ProjectSnapshot | ErrorResponse:
        """Read a pinned project snapshot and project its geometry at a given time."""
        def run() -> ProjectSnapshot:
            return scoped_snapshot(projected_snapshot(
                snapshot(request.project_id, request.world_version), request.effective_at,
            ), request.entity_ids)
        return await call(request.project_id, "QUERY_TWIN", run)

    @server.tool(annotations=COMPUTE)
    async def update_observation(request: UpdateObservationRequest) -> JobStatus | ErrorResponse:
        """Queue calibrated photo processing and poll for the stored proposal."""
        def run() -> JobStatus:
            return workflow.queue_capture(request.project_id, principal(), CaptureCommand(
                expected_version=request.world_version, artifact_id=request.artifact_id,
                observed_at=request.observed_at, calibration_markers=request.calibration_markers,
                entity_hints=request.entity_hints,
            ))
        return await call(request.project_id, "UPDATE_OBSERVATION", run)

    @server.tool(annotations=READ)
    async def assess_move_in(request: MoveInRequest) -> MotionPlanningResult | ErrorResponse:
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
        return await call(request.project_id, "ASSESS_MOVE_IN", run)

    @server.tool(annotations=READ)
    async def find_access_windows(request: AccessWindowsRequest) -> AccessWindowResult | ErrorResponse:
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
        return await call(request.project_id, "ACCESS_WINDOWS", run)

    @server.tool(annotations=COMPUTE)
    async def discover_dependencies(request: AnalysisToolRequest) -> DependencyDiscoveryResult | ErrorResponse:
        """Discover and record versioned evidence-backed dependencies."""
        def run() -> DependencyDiscoveryResult:
            result = analysis(request).discovery
            if result is None:
                raise invalid("No dependency result is available.", request.project_id)
            with workflow.project(request.project_id, principal()) as store:
                return result.model_copy(update={
                    "proofs": [proof_for(store, request.project_id, proof.proof_id) for proof in result.proofs],
                })
        return await call(request.project_id, "DISCOVER_DEPENDENCIES", run)

    @server.tool(annotations=COMPUTE)
    async def detect_anomalies(request: AnalysisToolRequest) -> ConstraintCheckResult | ErrorResponse:
        """Return modeled findings from the recorded reasoning pipeline."""
        def run() -> ConstraintCheckResult:
            result = analysis(request)
            return ConstraintCheckResult(
                project_id=result.project_id, world_version=result.world_version, status=result.status,
                findings=result.finding_records, limitations=result.limitations,
            )
        return await call(request.project_id, "DETECT_ANOMALIES", run)

    @server.tool(annotations=READ)
    async def trace_root_cause(request: TraceRootCauseRequest) -> RootCauseTrace | ErrorResponse:
        """Trace a recorded finding to source evidence and supported relationships."""
        def run() -> RootCauseTrace:
            with workflow.project(request.project_id, principal()) as store:
                return trace_for(store, request.project_id, request.finding_id)
        return await call(request.project_id, "TRACE_ROOT_CAUSE", run)

    @server.tool(annotations=COMPUTE)
    async def analyze_impact(request: AnalyzeImpactRequest) -> ImpactAnalysisResult | ErrorResponse:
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

                result = run_bundle(workflow, changed_snapshot(source, changes), AnalysisCommand(
                    expected_world_version=source.world_version, effective_at=request.effective_at,
                    entity_ids=request.entity_ids,
                )).impact
            else:
                result = analysis(request).impact
            if result is None:
                raise invalid("No impact result is available.", request.project_id)
            if changes:
                references = {item.evidence_id for change in changes for item in source.evidence
                              if item.evidence_id in change.evidence_ids}
                evidence = {item.evidence_id: item for item in result.evidence}
                evidence.update((item.evidence_id, item) for item in source.evidence
                                if item.evidence_id in references)
                label = f"scenario {request.scenario_id}" if request.scenario_id else "inline changes"
                result = result.model_copy(update={
                    "evidence": list(evidence.values()),
                    "assumptions": [*result.assumptions,
                                    f"Hypothetical {label} against project version {source.world_version}."],
                })
            return result
        return await call(request.project_id, "ANALYZE_IMPACT", run)

    @server.tool(annotations=COMPUTE)
    async def simulate_change(request: SimulateChangeRequest) -> ScenarioEvaluation | ErrorResponse:
        """Persist and evaluate an isolated change proposal without editing the project plan."""
        from passage.intelligence.spatial import plan_move
        from passage.intelligence.spatial.state import motion_input
        from passage.intelligence.temporal import changed_snapshot

        def run() -> ScenarioEvaluation:
            with workflow.project(request.project_id, principal(), write=True) as store:
                source = store.snapshot(request.project_id, request.parent_version)
            branch = changed_snapshot(source, request.changes)
            analysis_result = run_bundle(workflow, branch)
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
            request_key = json.dumps(request.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
            scenario = RecoveryScenario(
                project_id=request.project_id, world_version=request.parent_version,
                parent_version=request.parent_version, changes=request.changes,
                scenario_id=uuid5(request.project_id, "simulation:" + request_key),
                review_status="REVIEW_REQUIRED",
            )
            result = ScenarioEvaluation(
                project_id=request.project_id, world_version=request.parent_version, scenario=scenario,
                route_results=routes, schedule_result=analysis_result.impact, limitations=limits,
            )
            with workflow.project(request.project_id, principal(), write=True) as store:
                store.get_project(request.project_id, lock=True)
                if previous := store.maybe_record(request.project_id, "simulation", scenario.scenario_id):
                    return ScenarioEvaluation.model_validate(previous.payload)
                store.put_record(request.project_id, request.parent_version, "scenario", scenario.scenario_id,
                                 scenario.model_dump(mode="json"))
                store.put_record(request.project_id, request.parent_version, "simulation", scenario.scenario_id,
                                 result.model_dump(mode="json"))
                store.audit(request.project_id, "SCENARIO_SIMULATED", principal=principal(),
                            world_version=request.parent_version, details={"scenario_id": str(scenario.scenario_id)})
            return result
        return await call(request.project_id, "SIMULATE_CHANGE", run)

    @server.tool(annotations=COMPUTE)
    async def optimize_recovery(request: OptimizeRecoveryRequest) -> RecoveryResult | ErrorResponse:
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
            constraints = sorted(set(request.constraints) - {"candidate_ids", "permitted_windows"})
            inputs = {"options": options.model_dump(mode="json"), "constraints": constraints,
                      "scenarios": [item.model_dump(mode="json") for item in candidates]}
            key = json.dumps(inputs, sort_keys=True, separators=(",", ":"))
            run_id = uuid5(request.project_id, "recovery:" + key)
            result, checks = evaluate_scenarios(workflow, source, candidates, options, run_id, constraints=constraints)
            with workflow.project(request.project_id, principal(), write=True) as store:
                result = save_recovery(store, run_id, result, checks, inputs=inputs)
                store.audit(request.project_id, "RECOVERY_EVALUATED", principal=principal(),
                            world_version=source.world_version, details={"run_id": str(run_id)})
            return result
        return await call(request.project_id, "OPTIMIZE_RECOVERY", run)

    @server.tool(annotations=READ)
    async def get_investigation_results(
        request: InvestigationResultsRequest,
    ) -> RecordedInvestigationResult | ErrorResponse:
        """Read an explicitly selected analysis or recovery result for the current world version."""
        def run() -> RecordedInvestigationResult:
            project_id = request.project_id
            reference_id = request.reference_id
            with workflow.project(project_id, principal()) as store:
                if store.get_project(project_id).world_version != request.world_version:
                    raise invalid("Investigation requires the current world version.", project_id)
                if request.kind == "analysis":
                    record = store.record(project_id, "analysis", reference_id)
                    result = AnalysisBundle.model_validate(record.payload)
                else:
                    record = store.maybe_record(project_id, "scenario_result", reference_id)
                    if record is not None:
                        result = RecoveryResult.model_validate(record.payload)
                    else:
                        record = store.record(project_id, "recovery", reference_id)
                        result = RecoveryResult.model_validate(record.payload["result"])
                if record.world_version != request.world_version or (
                    result.project_id, result.world_version
                ) != (project_id, request.world_version):
                    raise invalid("The result belongs to a different world version.", project_id)
                return RecordedInvestigationResult(
                    project_id=project_id, world_version=request.world_version, kind=request.kind,
                    reference_id=record.record_id, recorded_at=record.recorded_at, result=result,
                    verifications=[result_for(store, project_id, key) for key in result.verification_ids],
                )
        return await call(request.project_id, "GET_INVESTIGATION_RESULTS", run)

    @server.tool(annotations=READ)
    async def get_evidence(request: GetEvidenceRequest) -> EvidenceLookup | ErrorResponse:
        """Retrieve an authorized source locator or dependency proof."""
        def run() -> EvidenceLookup:
            with workflow.project(request.project_id, principal()) as store:
                return evidence_for(store, request.project_id, request.reference_id, request.kind)
        return await call(request.project_id, "GET_EVIDENCE", run)

    @server.tool(annotations=READ)
    async def get_job_status(request: GetJobStatusRequest) -> JobStatus | ErrorResponse:
        """Retrieve a persisted job and its result reference."""
        return await call(request.project_id, "GET_JOB_STATUS", lambda: workflow.job(
            principal(), request.job_id, request.project_id,
        ))
