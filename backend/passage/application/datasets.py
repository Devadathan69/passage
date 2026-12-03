"""Catalog a source collection and project its evidence into a navigable twin."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import UUID, uuid5

import networkx as nx
from pydantic import Field, field_validator, model_validator
from sqlalchemy import Select, select

from passage.contracts.common import Contract, NonEmpty
from passage.contracts.evidence import Artifact
from passage.contracts.jobs import JobStatus
from passage.persistence.models import PlatformRecordRow
from passage.persistence.platform import JobClaim, PlatformStore

from .inputs import register_stream, verified_artifact_path
from .queries import missing
from .workflow import Workflow

OPERATION = "DATASET_IMPORT"
logger = logging.getLogger(__name__)


class DatasetSource(Contract):
    path: str = Field(min_length=1, max_length=4096)
    artifact_id: UUID

    @field_validator("path")
    @classmethod
    def relative_path(cls, value: str) -> str:
        path = PurePosixPath(value)
        if (
            path.is_absolute() or any(part in {"", ".", ".."} for part in value.split("/"))
            or "\\" in value or any(ord(char) < 32 for char in value)
        ):
            raise ValueError("Use a relative path within the selected dataset.")
        return value


class DatasetImport(Contract):
    name: NonEmpty = Field(max_length=120)
    sources: list[DatasetSource] = Field(min_length=1)
    idempotency_key: NonEmpty = Field(max_length=128)

    @model_validator(mode="after")
    def unique_paths(self) -> DatasetImport:
        if len({item.path for item in self.sources}) != len(self.sources):
            raise ValueError("Each dataset path must be unique.")
        return self


def queue_dataset(workflow: Workflow, project_id: UUID, principal: str | None, command: DatasetImport) -> JobStatus:
    with workflow.project(project_id, principal, write=True) as store:
        project = store.get_project(project_id, lock=True)
        key = f"{OPERATION}:{command.idempotency_key}"
        prior = store.job_for_key(project_id, key)
        payload = command.model_dump(mode="json", exclude={"idempotency_key"})
        payload["actor"] = principal
        if prior is None:
            # Resolve every source under this project's authorization before queuing.
            for artifact_id in {item.artifact_id for item in command.sources}:
                store.artifact(project_id, artifact_id)
        version = prior.world_version if prior else project.world_version
        job = store.enqueue(project_id, version, OPERATION, payload, key)
        if prior is None:
            store.put_record(project_id, version, "dataset", job.job_id, {
                "name": command.name,
                "source_count": len(command.sources),
            })
            store.audit(project_id, OPERATION + "_QUEUED", principal=principal, world_version=version, job_id=job.job_id)
        return job


def dataset_rows(project_id: UUID, dataset_id: UUID, kind: str) -> Select:
    return select(PlatformRecordRow).where(
        PlatformRecordRow.project_id == project_id,
        PlatformRecordRow.kind == kind,
        PlatformRecordRow.payload["dataset_id"].as_string() == str(dataset_id),
    )


def dataset_summary(store: PlatformStore, project_id: UUID, dataset_id: UUID, payload: dict) -> dict:
    job = store.job(dataset_id, project_id)
    return {"dataset_id": dataset_id, **payload, "job": job}


def _parse_ifc(path: Path, glb: Path, output: Path) -> tuple[dict, dict | None]:
    from passage.ingestion.native import PACKAGE_ROOT, PARSER_ENV

    environment = {key: os.environ[key] for key in PARSER_ENV if key in os.environ}
    environment.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", PYTHONPATH=str(PACKAGE_ROOT))
    try:
        subprocess.run(
            [sys.executable, "-m", "passage.intelligence.bim.dataset", str(path), str(glb), str(output)],
            cwd=PACKAGE_ROOT, env=environment, check=True, timeout=600,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        model = json.loads(output.read_text(encoding="utf-8"))
    except (subprocess.SubprocessError, OSError, ValueError) as error:
        logger.warning("dataset_ifc_parse_incomplete", extra={"fields": {"type": type(error).__name__}})
        return {
            "format": "IFC", "status": "review", "media_type": "application/x-step",
            "summary": "IFC conversion could not complete. The original model is available.",
            "metadata": {}, "preview": None,
        }, None
    graph = {"nodes": model.pop("nodes"), "edges": model.pop("edges")}
    return {
        "format": "IFC", "status": "parsed", "media_type": "application/x-step",
        "summary": "IFC entities and declared relationships were read from the source model.",
        "metadata": model, "preview": None,
    }, graph


def _source_result(workflow: Workflow, claim: JobClaim, artifact: Artifact, relative_path: str) -> tuple[dict, dict | None, Artifact | None]:
    from passage.ingestion.dataset_sources import inspect_source

    version = claim.status.world_version
    path = verified_artifact_path(workflow.storage, artifact)
    project_id = claim.status.project_id
    derived = None
    suffix = PurePosixPath(relative_path).suffix.lower()
    if suffix in {".ifc", ".las", ".obj"}:
        with TemporaryDirectory(dir=workflow.storage.root) as scratch:
            glb = Path(scratch) / "model.glb"
            if suffix == ".ifc":
                info, graph = _parse_ifc(path, glb, Path(scratch) / "model.json")
            else:
                from passage.intelligence.bim.dataset_mesh import extract_obj_preview
                from passage.intelligence.bim.dataset_points import extract_las_preview

                info = inspect_source(path, relative_path)
                graph = None
                converters = {
                    ".las": (extract_las_preview, "Point cloud sampled from the original LAS record."),
                    ".obj": (extract_obj_preview, "Untextured geometry read from the original OBJ mesh."),
                }
                converter, summary = converters[suffix]
                try:
                    info["metadata"].update(converter(path, glb))
                    info.update(status="parsed", summary=summary)
                except ValueError:
                    info.update(status="review", summary="3D preview could not be built. The original source was retained.")
            if info["status"] == "parsed" and glb.is_file():
                with glb.open("rb") as stream:
                    derived = register_stream(
                        workflow.storage, project_id=project_id, world_version=version,
                        kind="GLB", filename="dataset-model.glb", stream=stream,
                        synthetic=artifact.synthetic, source="dataset_model", derived_from_artifact_id=artifact.artifact_id,
                    )
    else:
        info = inspect_source(path, relative_path)
        graph = info.pop("graph", None)
    result = {
        **info,
        "dataset_id": str(claim.status.job_id),
        "artifact_id": str(artifact.artifact_id),
        "path": relative_path,
        "sha256": artifact.sha256,
        "size_bytes": artifact.size_bytes,
        "model_artifact_id": str(derived.artifact_id) if derived else None,
        "node_count": len(graph["nodes"]) if graph else 0,
        "edge_count": len(graph["edges"]) if graph else 0,
    }
    return result, graph, derived


def process_dataset(workflow: Workflow, claim: JobClaim, started: float) -> None:
    """Checkpoint per source so a restarted worker resumes the same import."""
    job = claim.status
    project_id, version, dataset_id = job.project_id, job.world_version, job.job_id
    sources = [DatasetSource.model_validate(item) for item in claim.payload["sources"]]
    # Give the viewer useful geometry and scheduling data while the rest of a large dataset runs.
    def priority(source: DatasetSource) -> tuple[int, str]:
        name = source.path.lower()
        rank = 0 if name.endswith((".pp", ".las")) else 1 if name.endswith(".ifc") else 2
        return rank, name

    for index, source in enumerate(sorted(sources, key=priority), 1):
        source_id = uuid5(dataset_id, source.path)
        with workflow.sessions() as session:
            store = PlatformStore(session)
            if store.maybe_record(project_id, "dataset_source", source_id) is not None:
                continue
            artifact = store.artifact(project_id, source.artifact_id)
        result, graph, derived = _source_result(workflow, claim, artifact, source.path)
        with workflow.sessions.begin() as session:
            store = PlatformStore(session)
            store.refresh_lease(dataset_id, claim.token, progress=index / len(sources))
            if derived:
                store.add_artifact(derived)
            if graph is not None:
                store.put_record(project_id, version, "dataset_graph", source_id, {"dataset_id": str(dataset_id), **graph})
            store.put_record(project_id, version, "dataset_source", source_id, result)
    with workflow.sessions.begin() as session:
        store = PlatformStore(session)
        store.finish(dataset_id, claim.token, result_id=dataset_id)
        store.audit(
            project_id, OPERATION + "_SUCCEEDED", principal=claim.payload.get("actor"),
            world_version=version, job_id=dataset_id, duration_ms=(perf_counter() - started) * 1000,
        )


def _file_links(store: PlatformStore, project_id: UUID, dataset_id: UUID, source_id: UUID, source: dict) -> list[dict]:
    rows = dataset_rows(project_id, dataset_id, "dataset_source")
    candidates = store.session.execute(rows.with_only_columns(
        PlatformRecordRow.record_id, PlatformRecordRow.payload["path"].as_string(),
        PlatformRecordRow.payload["sha256"].as_string(),
    )).all()
    folder = PurePosixPath(source["path"]).parent
    targets = {}
    for reference in source.get("file_references", []):
        value = PurePosixPath(reference["path"].replace("\\", "/"))
        if not value.is_absolute() and ".." not in value.parts:
            targets[str(folder / value)] = reference
    links = []
    for record_id, path, sha256 in candidates:
        if record_id == source_id:
            continue
        reference = targets.get(path)
        if reference:
            links.append({"source_id": record_id, "path": path, "kind": reference["kind"], "locator": reference["locator"]})
        if sha256 == source["sha256"]:
            links.append({"source_id": record_id, "path": path, "kind": "IDENTICAL_CONTENT", "locator": {"sha256": sha256}})
    return links


def source_detail(store: PlatformStore, project_id: UUID, dataset_id: UUID, source_id: UUID) -> dict:
    source = store.record(project_id, "dataset_source", source_id).payload
    if source["dataset_id"] != str(dataset_id):
        raise missing(project_id, "Dataset source")
    links = _file_links(store, project_id, dataset_id, source_id, source)
    for reference in source.get("references", []):
        global_id = reference["global_id"]
        matches = dataset_rows(project_id, dataset_id, "dataset_graph").where(
            PlatformRecordRow.payload["nodes"].contains([{"global_id": global_id}]),
        )
        for model in store.session.scalars(matches):
            graph_source = store.record(project_id, "dataset_source", model.record_id).payload
            for node in model.payload["nodes"]:
                if node.get("global_id") == global_id:
                    links.append({"source_id": model.record_id, "path": graph_source["path"], "node_id": node["id"],
                                  "kind": "DOCUMENT_IFC_REFERENCE", "status": "CANDIDATE", "locator": reference["locator"]})
    return {"source_id": source_id, **source, "links": links}


def graph_slice(store: PlatformStore, project_id: UUID, dataset_id: UUID, source_id: UUID,
                search: str, node_id: str | None, limit: int) -> dict:
    source = store.record(project_id, "dataset_source", source_id).payload
    if source["dataset_id"] != str(dataset_id):
        raise missing(project_id, "Dataset source")
    record = store.maybe_record(project_id, "dataset_graph", source_id)
    if record is None:
        return {"nodes": [], "edges": [], "cross_links": [], "total_nodes": 0, "total_edges": 0, "truncated": False}
    nodes = {item["id"]: item for item in record.payload["nodes"]}
    edges = record.payload["edges"]
    query = search.strip().casefold()
    cross_links = []
    if node_id:
        if node_id not in nodes:
            raise missing(project_id, "Dataset element")
        # Keep the neighborhood bounded without reducing the persisted IFC or schedule graph.
        touching = [item for item in edges if node_id in (item["source"], item["target"])]
        neighborhood = nx.MultiDiGraph()
        neighborhood.add_node(node_id)
        neighborhood.add_edges_from((edge["source"], edge["target"]) for edge in touching)
        reachable = list(dict.fromkeys([node_id, *neighborhood.successors(node_id), *neighborhood.predecessors(node_id)]))
        visible = reachable[:limit]
        omitted = len(reachable) > limit
        global_id = nodes[node_id].get("global_id")
        if global_id:
            matches = dataset_rows(project_id, dataset_id, "dataset_graph").where(
                PlatformRecordRow.record_id != source_id,
                PlatformRecordRow.payload["nodes"].contains([{"global_id": global_id}]),
            )
            for row in store.session.scalars(matches):
                other = store.record(project_id, "dataset_source", row.record_id).payload
                for match in row.payload["nodes"]:
                    if match.get("global_id") == global_id:
                        cross_links.append({"source_id": row.record_id, "path": other["path"], "node_id": match["id"],
                                            "kind": "SHARED_IFC_GLOBAL_ID", "status": "CANDIDATE", "value": global_id})
            documents = dataset_rows(project_id, dataset_id, "dataset_source").where(
                PlatformRecordRow.payload["references"].contains([{"global_id": global_id}]),
            )
            for row in store.session.scalars(documents):
                for reference in row.payload["references"]:
                    if reference["global_id"] == global_id:
                        cross_links.append({"source_id": row.record_id, "path": row.payload["path"],
                                            "kind": "DOCUMENT_IFC_REFERENCE", "status": "CANDIDATE",
                                            "value": global_id, "locator": reference["locator"]})
    else:
        matches = [key for key, node in nodes.items() if not query or any(
            query in str(node.get(field) or "").casefold() for field in ("label", "kind", "id", "global_id", "step_id", "tag", "task_code")
        )]
        if not query:
            related = (key for edge in edges for key in (edge["source"], edge["target"]))
            matches = list(dict.fromkeys([*related, *matches]))
        visible = matches[:limit]
        omitted = len(matches) > limit
    included = set(visible)
    filtered = [edge for edge in edges if edge["source"] in included and edge["target"] in included]
    return {
        "nodes": [nodes[key] for key in visible], "edges": filtered[:limit * 5], "cross_links": cross_links,
        "total_nodes": len(nodes), "total_edges": len(edges), "truncated": omitted or len(filtered) > limit * 5,
    }
