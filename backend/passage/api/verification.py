"""Read and replay scoped mathematical claims and their normalized inputs."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response

from passage.application.verification import (
    RecordedVerification,
    VerificationList,
    certificate_for,
    display_result,
    replay,
    result_for,
)
from passage.contracts.common import WorldVersion
from passage.intelligence.verification import VerificationRequest

from .dependencies import Principal
from .live import Live, Version

router = APIRouter(prefix="/api/v1/projects/{project_id}/verifications", tags=["formal verification"])


@router.get("")
def list_verifications(project_id: UUID, live: Live, principal: Principal,
                       world_version: Version = None, limit: Annotated[int, Query(ge=1, le=200)] = 100,
                       offset: Annotated[int, Query(ge=0)] = 0) -> VerificationList:
    with live.project(project_id, principal) as store:
        version = store.get_project(project_id).world_version if world_version is None else world_version
        rows = store.list_records(project_id, "formal_result", world_version=version, limit=limit + 1, offset=offset)
        return VerificationList(items=[display_result(record) for record in rows[:limit]],
                                next_offset=offset + limit if len(rows) > limit else None)


@router.get("/{verification_id}")
def get_verification(project_id: UUID, verification_id: UUID, live: Live, principal: Principal) -> RecordedVerification:
    with live.project(project_id, principal) as store:
        return result_for(store, project_id, verification_id)


@router.get("/{verification_id}/certificate")
def get_certificate(project_id: UUID, verification_id: UUID, live: Live,
                    principal: Principal, response: Response) -> VerificationRequest:
    with live.project(project_id, principal) as store:
        req = certificate_for(store, project_id, verification_id)
    response.headers["Content-Disposition"] = f'attachment; filename="passage-{verification_id}.json"'
    return req


@router.post("/{verification_id}/replay")
def replay_verification(project_id: UUID, verification_id: UUID, world_version: WorldVersion,
                        live: Live, principal: Principal) -> RecordedVerification:
    return replay(live, principal, project_id, verification_id, world_version)
