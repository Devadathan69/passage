"""Transport for uploaded inputs, durable jobs and recorded reasoning results."""

from collections.abc import AsyncGenerator
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
from typing import Annotated, BinaryIO, Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import ValidationError
from python_multipart.exceptions import MultipartParseError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.responses import FileResponse

from passage.application.commands import (
    AnalysisCommand,
    CaptureCommand,
    ImportCommand,
    MatchCorrectionCommand,
    MatchReviewRecord,
    PlanningContextCommand,
    ScenarioCommand,
    ScenarioRunCommand,
    UpdateEventCommand,
)
from passage.application.errors import PassageError, unavailable
from passage.application.ifc_bootstrap import IfcPreflight, inspect_registered_ifc
from passage.application.queries import (
    evidence_for,
    missing,
    observation_for,
    projected_snapshot,
    proof_for,
)
from passage.application.workflow import Workflow, invalid, safe_validation
from passage.contracts.analysis import (
    AnalysisBundle,
    AnomalyFinding,
    DependencyProof,
    GraphProjection,
    RecoveryResult,
    RecoveryScenario,
)
from passage.contracts.common import ErrorResponse, Timestamp, WorldVersion
from passage.contracts.evidence import Artifact
from passage.contracts.geometry import GeometryManifest, ObservationProposal
from passage.contracts.jobs import JobStatus
from passage.contracts.mcp import EvidenceLookup
from passage.contracts.snapshot import ProjectSnapshot
from passage.contracts.world import (
    CanonicalEntity,
    ProjectEvent,
    ReviewDecisionRequest,
    ReviewDecisionResult,
)

from .dependencies import Principal

router = APIRouter(prefix="/api/v1", responses={
    401: {"model": ErrorResponse}, 403: {"model": ErrorResponse},
    404: {"model": ErrorResponse}, 409: {"model": ErrorResponse},
    422: {"model": ErrorResponse}, 503: {"model": ErrorResponse},
})
IFC_PREFLIGHT_SLOT = BoundedSemaphore(1)
ArtifactKind = Literal["IFC", "DOCUMENT", "SCHEDULE", "EMAIL", "PHOTO", "SOURCE"]
ARTIFACT_KINDS = {"IFC", "DOCUMENT", "SCHEDULE", "EMAIL", "PHOTO", "SOURCE"}
IdempotencyKey = Annotated[str | None, Header(max_length=128)]
Version = Annotated[WorldVersion | None, Query()]


def get_workflow(request: Request) -> Workflow:
    return request.app.state.workflow


Live = Annotated[Workflow, Depends(get_workflow)]


class UploadTooLarge(MultiPartException):
    def __init__(self) -> None:
        super().__init__("Upload exceeds the configured size limit.")


class ArtifactMultipartParser(MultiPartParser):
    def __init__(
        self, request: Request, stream: AsyncGenerator[bytes, None], file: BinaryIO,
    ) -> None:
        super().__init__(request.headers, stream, max_files=1, max_fields=1, max_part_size=1024)
        self.file = file

    def on_headers_finished(self) -> None:
        super().on_headers_finished()
        upload = self._current_part.file
        if upload is not None:
            # Use artifact storage for the spool instead of the OS temporary volume.
            upload.file.close()
            upload.file = self.file


async def bounded_body(request: Request, limit: int) -> AsyncGenerator[bytes, None]:
    received = 0
    async for part in request.stream():
        received += len(part)
        if limit and received > limit:
            raise UploadTooLarge()
        yield part


@router.post(
    "/projects/{project_id}/artifacts", status_code=201, tags=["artifacts"],
    responses={413: {"model": ErrorResponse}},
    openapi_extra={"requestBody": {"required": True, "content": {
        "application/octet-stream": {"schema": {"type": "string", "format": "binary"}},
        "multipart/form-data": {"schema": {
            "type": "object", "required": ["file"], "properties": {
                "file": {"type": "string", "format": "binary"}, "kind": {"type": "string"},
            },
        }},
    }}},
)
async def upload(
    project_id: UUID, request: Request, response: Response, live: Live, principal: Principal,
    kind: ArtifactKind | None = None, filename: str | None = None,
) -> Artifact:
    def ensure_access() -> None:
        with live.project(project_id, principal, write=True):
            pass

    await run_in_threadpool(ensure_access)
    max_bytes = live.settings.artifact_max_bytes
    multipart = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    try:
        with await run_in_threadpool(live.storage.temporary_upload) as stream:
            if multipart == "multipart/form-data":
                body_limit = max_bytes + 64 * 1024 if max_bytes else 0
                parser = ArtifactMultipartParser(request, bounded_body(request, body_limit), stream)
                form = await parser.parse()
                upload_file = form.get("file")
                if not isinstance(upload_file, UploadFile):
                    raise invalid("Supply one file for the artifact.", project_id)
                kind, filename = form.get("kind", kind), upload_file.filename
                if max_bytes and (upload_file.size or 0) > max_bytes:
                    raise UploadTooLarge()
            else:
                if not filename:
                    raise invalid("Supply a filename for the artifact.", project_id)
                async for part in bounded_body(request, max_bytes):
                    await run_in_threadpool(stream.write, part)
            if not filename or (kind is not None and (
                not isinstance(kind, str) or kind not in ARTIFACT_KINDS
            )):
                raise invalid("Supply a filename and a valid artifact kind.", project_id)
            artifact = await run_in_threadpool(
                live.upload_stream, project_id, principal, kind, filename, stream,
            )
    except UploadTooLarge as exc:
        raise PassageError(413, "VALIDATION_ERROR", exc.message, project_id=project_id) from None
    except (MultiPartException, MultipartParseError):
        raise invalid("The artifact upload is invalid.", project_id) from None
    except OSError as exc:
        raise unavailable() from exc
    response.headers["Location"] = f"/api/v1/projects/{project_id}/artifacts/{artifact.artifact_id}"
    return artifact


@router.get("/projects/{project_id}/artifacts", tags=["artifacts"])
def list_artifacts(
    project_id: UUID, live: Live, principal: Principal,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[Artifact]:
    with live.project(project_id, principal) as store:
        return store.list_artifacts(project_id, limit=limit, offset=offset)


@router.get("/projects/{project_id}/artifacts/{artifact_id}/ifc-preflight", tags=["artifacts"])
def ifc_preflight(
    project_id: UUID, artifact_id: UUID, live: Live, principal: Principal,
    storey_global_id: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
) -> IfcPreflight:
    with live.project(project_id, principal) as store:
        artifact = store.artifact(project_id, artifact_id)
    if artifact.kind != "IFC":
        raise invalid("Select a registered IFC artifact.", project_id)
    if not IFC_PREFLIGHT_SLOT.acquire(blocking=False):
        raise PassageError(
            503, "UNAVAILABLE", "Another IFC inspection is running. Try again shortly.",
            project_id=project_id,
        )
    try:
        path = live.storage.path_for(artifact.sha256)
        if not path.is_file():
            raise unavailable()
        with TemporaryDirectory() as directory:
            return inspect_registered_ifc(
                Path(directory), artifact.sha256, artifact.size_bytes, storey_global_id,
                source_path=path,
            )
    except ValueError:
        raise invalid("The model could not be inspected within the supported IFC limits.", project_id) from None
    except OSError as exc:
        raise unavailable() from exc
    finally:
        IFC_PREFLIGHT_SLOT.release()


@router.get("/projects/{project_id}/jobs", tags=["jobs"])
def list_project_jobs(
    project_id: UUID, live: Live, principal: Principal,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[JobStatus]:
    with live.project(project_id, principal) as store:
        return store.list_jobs(project_id, limit=limit, offset=offset)


@router.get("/projects/{project_id}/artifacts/{artifact_id}", tags=["artifacts"], response_class=Response)
def download(project_id: UUID, artifact_id: UUID, live: Live, principal: Principal) -> Response:
    artifact, path = live.download(project_id, principal, artifact_id)
    return FileResponse(path, media_type=artifact.mime_type, headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(artifact.file_name, safe=""),
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
    })


@router.post("/projects/{project_id}/imports", status_code=202, tags=["jobs"])
def start_import(project_id: UUID, command: ImportCommand, live: Live, principal: Principal,
                 idempotency_key: IdempotencyKey = None) -> JobStatus:
    return live.queue(project_id, principal, "IMPORT", command, header_key=idempotency_key)


@router.get("/jobs/{job_id}", tags=["jobs"])
def get_job_status(job_id: UUID, live: Live, principal: Principal) -> JobStatus:
    return live.job(principal, job_id)


@router.get("/projects/{project_id}/snapshot", tags=["world"])
def get_snapshot(project_id: UUID, live: Live, principal: Principal,
                 version: Version = None, at: Annotated[Timestamp | None, Query()] = None) -> ProjectSnapshot:
    with live.project(project_id, principal) as store:
        snapshot = store.snapshot(project_id, version)
    return projected_snapshot(snapshot, at)


@router.get("/projects/{project_id}/geometry", tags=["world"])
def get_geometry(project_id: UUID, live: Live, principal: Principal,
                 version: Version = None, at: Annotated[Timestamp | None, Query()] = None) -> GeometryManifest:
    result = get_snapshot(project_id, live, principal, version, at).geometry
    if result is None:
        raise missing(project_id, "Geometry")
    return result


@router.get("/projects/{project_id}/entities/{entity_id}", tags=["world"])
def get_entity(project_id: UUID, entity_id: UUID, live: Live, principal: Principal,
               version: Version = None) -> CanonicalEntity:
    with live.project(project_id, principal) as store:
        snapshot = store.snapshot(project_id, version)
    result = next((item for item in snapshot.entities if item.entity_id == entity_id), None)
    if result is None:
        raise missing(project_id, "Entity")
    return result


@router.get("/projects/{project_id}/graph", tags=["world"])
def get_graph(project_id: UUID, live: Live, principal: Principal, version: Version = None) -> GraphProjection:
    from passage.intelligence.graph import build_graph

    with live.project(project_id, principal) as store:
        snapshot = store.snapshot(project_id, version)
    return build_graph(snapshot)


@router.get("/projects/{project_id}/events", tags=["world"])
def list_events(project_id: UUID, live: Live, principal: Principal) -> list[ProjectEvent]:
    with live.project(project_id, principal) as store:
        return store.list_events(project_id)


@router.post("/projects/{project_id}/planning-context", status_code=202, tags=["world"])
def set_planning_context(
    project_id: UUID, command: PlanningContextCommand, live: Live, principal: Principal,
    idempotency_key: IdempotencyKey = None,
) -> JobStatus:
    return live.queue(project_id, principal, "PLANNING_CONTEXT", command, header_key=idempotency_key)


@router.post("/projects/{project_id}/events", status_code=202, tags=["world"])
def create_event(project_id: UUID, command: UpdateEventCommand, live: Live, principal: Principal,
                 idempotency_key: IdempotencyKey = None) -> JobStatus:
    return live.queue(project_id, principal, "UPDATE", command, header_key=idempotency_key)


@router.post("/projects/{project_id}/observations", status_code=201, tags=["review"])
def submit_observation(project_id: UUID, command: CaptureCommand, live: Live,
                       principal: Principal) -> ObservationProposal:
    try:
        return live.capture(project_id, principal, command)
    except ValidationError as exc:
        raise safe_validation(exc, project_id) from None


@router.get("/projects/{project_id}/observations/{observation_id}", tags=["review"])
def get_observation(project_id: UUID, observation_id: UUID, live: Live,
                    principal: Principal) -> ObservationProposal:
    with live.project(project_id, principal) as store:
        return observation_for(store, project_id, observation_id)


@router.get("/projects/{project_id}/matches/{match_id}", tags=["review"])
def get_match(project_id: UUID, match_id: UUID, live: Live, principal: Principal) -> MatchReviewRecord:
    with live.project(project_id, principal) as store:
        return MatchReviewRecord.model_validate(store.record(project_id, "match", match_id).payload)


@router.post("/projects/{project_id}/matches/{match_id}/corrections", status_code=202, tags=["review"])
def correct_match(project_id: UUID, match_id: UUID, command: MatchCorrectionCommand, live: Live,
                  principal: Principal) -> JobStatus:
    return live.correct_match(project_id, principal, match_id, command)


@router.post("/projects/{project_id}/reviews", status_code=201, tags=["review"])
def submit_review(project_id: UUID, command: ReviewDecisionRequest, live: Live,
                  principal: Principal) -> ReviewDecisionResult:
    return live.review(project_id, principal, command)


@router.post("/projects/{project_id}/analyses", status_code=202, tags=["analysis"])
def start_analysis(project_id: UUID, command: AnalysisCommand, live: Live, principal: Principal,
                   idempotency_key: IdempotencyKey = None) -> JobStatus:
    return live.queue(project_id, principal, "ANALYSIS", command, header_key=idempotency_key)


@router.get("/projects/{project_id}/analyses/{run_id}", tags=["analysis"])
def get_analysis(project_id: UUID, run_id: UUID, response: Response, live: Live,
                 principal: Principal) -> AnalysisBundle:
    with live.project(project_id, principal) as store:
        result = store.analysis(project_id, run_id)
        if result.world_version != store.get_project(project_id).world_version:
            response.headers["X-Passage-Historical"] = "true"
        return result


@router.get("/projects/{project_id}/findings", tags=["analysis"])
def list_findings(project_id: UUID, live: Live, principal: Principal,
                  version: Version = None) -> list[AnomalyFinding]:
    with live.project(project_id, principal) as store:
        selected = store.get_project(project_id).world_version if version is None else version
        return [
            AnomalyFinding.model_validate(item.payload)
            for item in store.list_records(project_id, "finding", world_version=selected)
        ]


@router.get("/projects/{project_id}/proofs/{proof_id}", tags=["analysis"])
def get_proof(project_id: UUID, proof_id: UUID, live: Live, principal: Principal) -> DependencyProof:
    with live.project(project_id, principal) as store:
        return proof_for(store, project_id, proof_id)


@router.get("/projects/{project_id}/evidence/{reference_id}", tags=["analysis"])
def get_evidence(project_id: UUID, reference_id: UUID, live: Live, principal: Principal) -> EvidenceLookup:
    with live.project(project_id, principal) as store:
        return evidence_for(store, project_id, reference_id, "evidence")


@router.post("/projects/{project_id}/scenarios", status_code=201, tags=["scenarios"])
def create_scenario(project_id: UUID, command: ScenarioCommand, live: Live,
                    principal: Principal) -> RecoveryScenario:
    return live.create_scenario(project_id, principal, command)


@router.post("/projects/{project_id}/scenarios/{scenario_id}/evaluate", status_code=202, tags=["scenarios"])
def evaluate_scenario(project_id: UUID, scenario_id: UUID, command: ScenarioRunCommand,
                      live: Live, principal: Principal) -> JobStatus:
    return live.queue_scenario(project_id, principal, scenario_id, command)


@router.get("/projects/{project_id}/scenarios/{scenario_id}", tags=["scenarios"])
def get_scenario(project_id: UUID, scenario_id: UUID, live: Live, principal: Principal) -> RecoveryScenario:
    with live.project(project_id, principal) as store:
        return RecoveryScenario.model_validate(store.record(project_id, "scenario", scenario_id).payload)


@router.get("/projects/{project_id}/scenario-results/{result_id}", tags=["scenarios"])
def get_scenario_result(project_id: UUID, result_id: UUID, live: Live, principal: Principal) -> RecoveryResult:
    with live.project(project_id, principal) as store:
        record = store.record(project_id, "scenario_result", result_id)
        return RecoveryResult.model_validate(record.payload)


@router.get("/projects/{project_id}/metrics", tags=["jobs"])
def get_metrics(project_id: UUID, live: Live, principal: Principal) -> dict:
    with live.project(project_id, principal) as store:
        return store.metrics(project_id) | {"model_provider": live.settings.model_provider}
