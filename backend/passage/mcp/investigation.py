"""Wire types for retrieving an explicitly selected investigation result."""

from typing import Literal
from uuid import UUID

from passage.contracts.analysis import AnalysisBundle, RecoveryResult
from passage.contracts.common import ProjectScoped, Timestamp
from passage.contracts.mcp import SnapshotToolInput


class InvestigationResultsRequest(SnapshotToolInput):
    kind: Literal["analysis", "recovery"]
    reference_id: UUID


class RecordedInvestigationResult(ProjectScoped):
    kind: Literal["analysis", "recovery"]
    reference_id: UUID
    recorded_at: Timestamp
    result: AnalysisBundle | RecoveryResult
