"""Register the typed domain tools reserved for M7 and M8."""

from mcp.server.fastmcp import FastMCP

from passage.application.errors import not_implemented
from passage.contracts.common import ErrorResponse
from passage.contracts.mcp import (
    AccessWindowsRequest,
    AnalysisToolRequest,
    AnalyzeImpactRequest,
    BuildTwinRequest,
    GetEvidenceRequest,
    GetJobStatusRequest,
    MoveInRequest,
    OptimizeRecoveryRequest,
    QueryTwinRequest,
    SimulateChangeRequest,
    TraceRootCauseRequest,
    UpdateObservationRequest,
)


def register_twin_tools(server: FastMCP) -> None:
    @server.tool()
    def build_twin(request: BuildTwinRequest) -> ErrorResponse:
        """Planned. Import project artifacts into the versioned world model."""
        return not_implemented("build_twin", request.project_id).response

    @server.tool()
    def query_twin_at_time(request: QueryTwinRequest) -> ErrorResponse:
        """Planned. Inspect physical and project records at an effective time."""
        return not_implemented("query_twin_at_time", request.project_id).response

    @server.tool()
    def update_observation(request: UpdateObservationRequest) -> ErrorResponse:
        """Planned. Process object-only calibrated field evidence into a proposal."""
        return not_implemented("update_observation", request.project_id).response

    @server.tool()
    def assess_move_in(request: MoveInRequest) -> ErrorResponse:
        """Planned. Assess modeled movement feasibility and source coverage."""
        return not_implemented("assess_move_in", request.project_id).response

    @server.tool()
    def find_access_windows(request: AccessWindowsRequest) -> ErrorResponse:
        """Planned. Evaluate windows for the full planned movement interval."""
        return not_implemented("find_access_windows", request.project_id).response


def register_reasoning_tools(server: FastMCP) -> None:
    @server.tool()
    def discover_dependencies(request: AnalysisToolRequest) -> ErrorResponse:
        """Planned. Discover conditional constraints and attach versioned proofs."""
        return not_implemented("discover_dependencies", request.project_id).response

    @server.tool()
    def detect_anomalies(request: AnalysisToolRequest) -> ErrorResponse:
        """Planned. Check modeled constraints across project records."""
        return not_implemented("detect_anomalies", request.project_id).response

    @server.tool()
    def trace_root_cause(request: TraceRootCauseRequest) -> ErrorResponse:
        """Planned. Trace the evidence and typed relationships behind a finding."""
        return not_implemented("trace_root_cause", request.project_id).response

    @server.tool()
    def analyze_impact(request: AnalyzeImpactRequest) -> ErrorResponse:
        """Planned. Evaluate schedule and functional impacts for a proposed change."""
        return not_implemented("analyze_impact", request.project_id).response


def register_recovery_and_evidence_tools(server: FastMCP) -> None:
    @server.tool()
    def simulate_change(request: SimulateChangeRequest) -> ErrorResponse:
        """Planned. Evaluate an isolated alternative world state."""
        return not_implemented("simulate_change", request.project_id).response

    @server.tool()
    def optimize_recovery(request: OptimizeRecoveryRequest) -> ErrorResponse:
        """Planned. Evaluate alternatives against declared constraints and objectives."""
        return not_implemented("optimize_recovery", request.project_id).response

    @server.tool()
    def get_evidence(request: GetEvidenceRequest) -> ErrorResponse:
        """Planned. Retrieve an authorized evidence or proof record."""
        return not_implemented("get_evidence", request.project_id).response

    @server.tool()
    def get_job_status(request: GetJobStatusRequest) -> ErrorResponse:
        """Planned. Retrieve the persisted state of a background job."""
        return not_implemented("get_job_status", request.project_id).response
