"""Authorized source catalog, model and graph endpoints for dataset imports."""

from uuid import UUID

from fastapi import APIRouter, Query, Response
from fastapi.responses import FileResponse

from passage.application.datasets import (
    DatasetImport,
    dataset_rows,
    dataset_summary,
    graph_slice,
    queue_dataset,
    source_detail,
)
from passage.application.inputs import verified_artifact_path
from passage.application.queries import missing
from passage.contracts.jobs import JobStatus
from passage.persistence.models import PlatformRecordRow

from .dependencies import Principal
from .live import Live

router = APIRouter(prefix="/api/v1/projects/{project_id}/datasets", tags=["datasets"])


@router.post("", status_code=202)
def start_dataset(project_id: UUID, command: DatasetImport, live: Live, principal: Principal,
                  response: Response) -> JobStatus:
    job = queue_dataset(live, project_id, principal, command)
    response.headers["Location"] = f"/api/v1/projects/{project_id}/datasets/{job.job_id}"
    return job


@router.get("")
def datasets(project_id: UUID, live: Live, principal: Principal) -> list[dict]:
    with live.project(project_id, principal) as store:
        return [dataset_summary(store, project_id, item.record_id, item.payload)
                for item in store.list_records(project_id, "dataset")]


@router.get("/{dataset_id}")
def catalog(project_id: UUID, dataset_id: UUID, live: Live, principal: Principal) -> dict:
    fields = ("path", "format", "status", "size_bytes", "model_artifact_id", "node_count", "edge_count")
    with live.project(project_id, principal) as store:
        receipt = store.record(project_id, "dataset", dataset_id)
        statement = dataset_rows(project_id, dataset_id, "dataset_source")
        payload = PlatformRecordRow.payload
        rows = store.session.execute(statement.with_only_columns(
            PlatformRecordRow.record_id, *(payload[field] for field in fields),
        ).order_by(payload["path"].as_string()))
        sources = [{"source_id": row[0], **dict(zip(fields, row[1:], strict=True))} for row in rows]
        return {**dataset_summary(store, project_id, dataset_id, receipt.payload), "sources": sources}


@router.get("/{dataset_id}/sources/{source_id}")
def source(project_id: UUID, dataset_id: UUID, source_id: UUID, live: Live, principal: Principal) -> dict:
    with live.project(project_id, principal) as store:
        return source_detail(store, project_id, dataset_id, source_id)


@router.get("/{dataset_id}/sources/{source_id}/graph")
def graph(project_id: UUID, dataset_id: UUID, source_id: UUID, live: Live, principal: Principal,
          q: str = Query("", max_length=200), node: str | None = Query(None, max_length=200),
          limit: int = Query(50, ge=1, le=200)) -> dict:
    with live.project(project_id, principal) as store:
        return graph_slice(store, project_id, dataset_id, source_id, q, node, limit)


@router.get("/{dataset_id}/sources/{source_id}/preview")
def preview(project_id: UUID, dataset_id: UUID, source_id: UUID, live: Live, principal: Principal) -> FileResponse:
    with live.project(project_id, principal) as store:
        item = store.record(project_id, "dataset_source", source_id).payload
        media = item["media_type"]
        safe_types = {"application/pdf", "image/png", "image/jpeg", "image/webp", "image/gif", "video/mp4", "video/webm"}
        if item["dataset_id"] != str(dataset_id) or item["status"] != "parsed" or media not in safe_types:
            raise missing(project_id, "Dataset preview")
        artifact = store.artifact(project_id, UUID(item["artifact_id"]))
    path = verified_artifact_path(live.storage, artifact)
    return FileResponse(path, media_type=media, headers={
        "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox; default-src 'none'",
        "Cache-Control": "private, no-cache",
    })


@router.get("/{dataset_id}/sources/{source_id}/alignments")
def alignments(project_id: UUID, dataset_id: UUID, source_id: UUID, live: Live, principal: Principal) -> list[dict]:
    from passage.intelligence.bim.dataset_alignment import match_local_model_frames

    with live.project(project_id, principal) as store:
        primary = store.record(project_id, "dataset_source", source_id).payload
        if primary["dataset_id"] != str(dataset_id):
            raise missing(project_id, "Dataset source")
        registration = primary["metadata"].get("frame", {}).get("local_registration", {})
        signature = registration.get("root_signature") if registration else None
        if not signature or not primary["model_artifact_id"]:
            return []
        payload = PlatformRecordRow.payload
        matching = dataset_rows(project_id, dataset_id, "dataset_source").where(
            PlatformRecordRow.record_id != source_id,
            payload["metadata"]["frame"]["local_registration"]["root_signature"].as_string() == signature,
            payload["model_artifact_id"].as_string().is_not(None),
            payload["sha256"].as_string() != primary["sha256"],
        )
        matches = []
        for row in store.session.scalars(matching):
            other = row.payload
            alignment = match_local_model_frames(primary["metadata"], other["metadata"])
            if alignment:
                matches.append({"source_id": row.record_id, "path": other["path"],
                                "model_artifact_id": other["model_artifact_id"], **alignment})
        return sorted(matches, key=lambda item: item["path"])
