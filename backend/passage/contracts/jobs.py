"""Persistent job and error envelopes shared by REST and MCP."""

from typing import Literal
from uuid import UUID

from pydantic import Field

from .common import ErrorResponse, NonEmpty, ProjectScoped, Score, Timestamp


class JobStatus(ProjectScoped):
    job_id: UUID
    operation: NonEmpty
    status: Literal[
        "QUEUED", "RUNNING", "WAITING_FOR_REVIEW", "SUCCEEDED", "FAILED_RETRYABLE", "FAILED_FINAL",
    ]
    attempt_count: int = Field(ge=0)
    created_at: Timestamp
    updated_at: Timestamp
    progress: Score | None = None
    result_id: UUID | None = None
    retry_at: Timestamp | None = None
    error: ErrorResponse | None = None
