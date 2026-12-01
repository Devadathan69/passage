"""Boundary errors that carry only safe, serializable detail."""

from uuid import UUID

from passage.contracts.common import ErrorCode, ErrorResponse


class PassageError(Exception):
    def __init__(
        self,
        status_code: int,
        code: ErrorCode,
        message: str,
        *,
        project_id: UUID | None = None,
        operation: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.response = ErrorResponse(
            code=code, message=message, project_id=project_id, operation=operation
        )


def unavailable() -> PassageError:
    return PassageError(503, "UNAVAILABLE", "The required service is unavailable.")


def not_implemented(operation: str, project_id: UUID | None = None) -> PassageError:
    return PassageError(
        501,
        "NOT_IMPLEMENTED",
        "This operation is scheduled after Phase 0.",
        project_id=project_id,
        operation=operation,
    )
