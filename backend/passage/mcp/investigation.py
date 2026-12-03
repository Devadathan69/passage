"""Wire types for retrieving an explicitly selected investigation result."""

from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from passage.application.verification import RecordedVerification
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
    verifications: list[RecordedVerification] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_verification_scope(self):
        for check in self.verifications:
            if (
                (check.project_id, check.world_version, check.analysis_id)
                != (self.project_id, self.world_version, self.reference_id)
                or check.verification_id not in self.result.verification_ids
            ):
                raise ValueError("Formal verification must belong to the selected analysis or recovery result")
        return self
