"""Validate evidence and convert it into a versioned draft before it can be published."""

from __future__ import annotations

import csv
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from io import BytesIO
from os import link
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, BinaryIO
from uuid import UUID, uuid4, uuid5

from pydantic import Field

from passage.application.commands import DocumentRole
from passage.application.errors import PassageError, unavailable
from passage.application.ifc_bootstrap import (
    IfcBindingReview,
    inspect_registered_ifc,
    prepare_ifc_bindings,
    record_ifc_source,
)
from passage.contracts.common import Contract, NonEmpty, Point3, TimeInterval
from passage.contracts.evidence import (
    Artifact,
    EvidenceLocator,
    EvidenceReference,
    TimeLocator,
    WholeArtifact,
)
from passage.contracts.geometry import GeometryImportResult, IfcImportInput
from passage.contracts.schedule import DeliveryEvent, PurchaseOrderLine
from passage.contracts.snapshot import ProjectSnapshot
from passage.contracts.world import Project
from passage.ingestion.documents import (
    DATE,
    MAX_TEXT_LENGTH,
    SUPERSEDED_ESTIMATE,
    TextSource,
    arrival_clause,
    email_source,
    pdf_source,
    purchase_rows,
    read_arrival,
)
from passage.ingestion.identity import AssetReferences
from passage.ingestion.native import run_parser
from passage.providers import ProviderStatus, ProviderUsage, StructuredExtractionProvider
from passage.storage.local import LocalArtifactStore
from passage.storage.validation import infer_upload_kind, validate_artifact_stream

RESOLVED = {"EXACT_MATCH", "HUMAN_REVIEWED"}
DOCUMENT_TYPES = {"text/csv", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
MAX_IN_MEMORY_ARTIFACT_BYTES = 32 * 1024 * 1024


class ImportReviewRequired(PassageError):
    def __init__(
        self,
        project_id: UUID,
        message: str,
        *,
        candidate_entity_ids: tuple[UUID, ...] = (),
        evidence: list[EvidenceReference] | None = None,
        extraction_candidate: ArrivalCandidate | None = None,
        provider_usage: ProviderUsage | None = None,
        provider_status: ProviderStatus | None = None,
    ):
        super().__init__(409, "CONFLICT", message, project_id=project_id)
        self.candidate_entity_ids = candidate_entity_ids
        self.evidence = evidence or []
        self.extraction_candidate = extraction_candidate
        self.provider_usage = provider_usage
        self.provider_status = provider_status


@dataclass(frozen=True)
class ImportResult:
    snapshot: ProjectSnapshot
    artifacts: tuple[Artifact, ...] = ()


class IfcOptions(Contract):
    storey_global_id: NonEmpty | None = None
    entity_bindings: dict[str, UUID] = {}
    declared_complete_storey: bool = False
    local_origin: Point3 | None = None


class TableOptions(Contract):
    sheet: NonEmpty | None = None


class ArrivalCandidate(Contract):
    estimated_arrival: str = Field(max_length=48)
    line_reference: str = Field(max_length=200)
    asset_tag: str = Field(max_length=200)
    source_quote: str = Field(max_length=1000)


def register_bytes(
    storage: LocalArtifactStore,
    *,
    project_id: UUID,
    world_version: int,
    kind: str,
    filename: str,
    content: bytes,
    synthetic: bool,
    source: str = "upload",
    derived_from_artifact_id: UUID | None = None,
) -> Artifact:
    return register_stream(
        storage, project_id=project_id, world_version=world_version, kind=kind, filename=filename,
        stream=BytesIO(content), synthetic=synthetic, source=source,
        derived_from_artifact_id=derived_from_artifact_id,
    )


def register_stream(
    storage: LocalArtifactStore,
    *,
    project_id: UUID,
    world_version: int,
    kind: str | None,
    filename: str,
    stream: BinaryIO,
    synthetic: bool,
    source: str = "upload",
    derived_from_artifact_id: UUID | None = None,
) -> Artifact:
    selected_kind = kind or infer_upload_kind(filename)
    try:
        try:
            mime_type = validate_artifact_stream(filename, selected_kind, stream)
        except ValueError:
            if kind is not None or selected_kind == "SOURCE":
                raise
            selected_kind = "SOURCE"
            mime_type = validate_artifact_stream(filename, selected_kind, stream)
        stream.seek(0)
        digest, size_bytes = storage.put_stream(stream)
    except UnicodeError as error:
        raise PassageError(
            422,
            "VALIDATION_ERROR",
            "Provide UTF-8 text and filenames.",
            project_id=project_id,
        ) from error
    except ValueError as error:
        raise PassageError(
            422,
            "VALIDATION_ERROR",
            str(error),
            project_id=project_id,
        ) from error
    except OSError as error:
        raise unavailable() from error
    return Artifact(
        project_id=project_id,
        world_version=world_version,
        artifact_id=uuid4(),
        kind=selected_kind,
        file_name=filename,
        sha256=digest,
        mime_type=mime_type,
        size_bytes=size_bytes,
        source=source,
        revision=1,
        uploaded_at=datetime.now(UTC),
        synthetic=synthetic,
        derived_from_artifact_id=derived_from_artifact_id,
    )


def read_artifact(storage: LocalArtifactStore, artifact: Artifact) -> bytes:
    if artifact.size_bytes > MAX_IN_MEMORY_ARTIFACT_BYTES:
        raise PassageError(
            422, "VALIDATION_ERROR", "The source exceeds the supported in-memory parser size.",
            project_id=artifact.project_id,
        )
    try:
        return storage.read_verified(artifact.sha256, artifact.size_bytes)
    except (OSError, ValueError) as error:
        raise unavailable() from error


def verified_artifact_path(storage: LocalArtifactStore, artifact: Artifact) -> Path:
    try:
        return storage.verified_path(artifact.sha256, artifact.size_bytes)
    except (OSError, ValueError) as error:
        raise unavailable() from error


def apply_import(
    snapshot: ProjectSnapshot,
    artifact: Artifact,
    content: bytes | None,
    options: dict[str, Any] | None = None,
    *,
    role: DocumentRole | None = None,
    storage: LocalArtifactStore | None = None,
    provider: StructuredExtractionProvider | None = None,
) -> ImportResult:
    """Apply an uploaded source to a copy of a caller-owned target-version draft."""
    if (
        artifact.project_id != snapshot.project_id
        or artifact.world_version > snapshot.world_version
    ):
        raise PassageError(404, "NOT_FOUND", "No such artifact in this project.")
    if content is not None and (
        len(content) != artifact.size_bytes
        or hashlib.sha256(content).hexdigest() != artifact.sha256
    ):
        raise unavailable()

    draft = snapshot.model_copy(deep=True)
    _attach(draft, artifact)
    derived = ()
    try:
        if artifact.kind == "IFC":
            if role is not None:
                raise ValueError("IFC sources do not take a document role.")
            if storage is None:
                raise unavailable()
            derived = (
                _apply_ifc(
                    draft, artifact, content, IfcOptions.model_validate(options or {}), storage
                ),
            )
        elif role == "EVIDENCE" or (role is None and artifact.kind == "SOURCE"):
            if content is None:
                if storage is None:
                    raise unavailable()
                verified_artifact_path(storage, artifact)
            _attach_evidence(draft, _evidence(draft, artifact, "registered_source", WholeArtifact()))
        elif content is None:
            raise unavailable()
        elif role in {"PROCUREMENT", "SCHEDULE", "DATASHEET", "CONNECTIVITY"}:
            from passage.application.document_inputs import apply_document

            apply_document(draft, artifact, content, role, sheet=TableOptions.model_validate(options or {}).sheet)
        elif role == "ETA_UPDATE" and artifact.mime_type not in {
            "message/rfc822", "application/pdf", "text/plain", "text/markdown",
        }:
            raise ValueError("ETA input requires an email, PDF or text.")
        elif artifact.mime_type in DOCUMENT_TYPES:
            _apply_rows(draft, artifact, content, TableOptions.model_validate(options or {}).sheet)
        elif artifact.mime_type in {
            "message/rfc822",
            "application/pdf",
            "text/plain",
            "text/markdown",
        }:
            if options:
                raise ValueError("Unexpected document import options.")
            _apply_eta(draft, artifact, content, provider)
        else:
            raise ValueError(
                "Artifact format is available as evidence but has no standalone importer."
            )
        return ImportResult(ProjectSnapshot.model_validate(draft.model_dump()), derived)
    except (ValueError, csv.Error, LookupError, OverflowError) as error:
        raise PassageError(
            422,
            "VALIDATION_ERROR",
            "The uploaded source or import options contain unsupported or invalid data.",
            project_id=snapshot.project_id,
        ) from error


def rebind_baseline(
    template: ProjectSnapshot,
    project: Project,
    artifact_bindings: dict[UUID, Artifact],
) -> ProjectSnapshot:
    """Map a baseline template's IDs onto the target project and bind verified sources."""
    if (
        template.geometry is not None
        or template.events
        or template.observations
        or template.world_version != 0
        or template.version.parent_version is not None
    ):
        raise PassageError(422, "VALIDATION_ERROR", "Provide a source-only version-zero baseline.")
    original_artifacts = {artifact.artifact_id: artifact for artifact in template.artifacts}
    if (
        len(original_artifacts) != len(template.artifacts)
        or original_artifacts.keys() != artifact_bindings.keys()
        or len({item.artifact_id for item in artifact_bindings.values()}) != len(artifact_bindings)
        or any(
            candidate.project_id != project.project_id
            or candidate.world_version > project.world_version
            or (candidate.sha256, candidate.size_bytes, candidate.revision, candidate.kind)
            != (required.sha256, required.size_bytes, required.revision, required.kind)
            for key, required in original_artifacts.items()
            for candidate in (artifact_bindings[key],)
        )
    ):
        raise PassageError(
            422,
            "VALIDATION_ERROR",
            "Every baseline source must match an uploaded artifact.",
            project_id=project.project_id,
        )

    original_project_id = template.project_id
    evidence_ids = {reference.evidence_id for reference in template.evidence}
    if len(evidence_ids) != len(template.evidence) or any(
        ref.artifact_id not in original_artifacts
        or ref.source_version != original_artifacts[ref.artifact_id].revision
        for ref in template.evidence
    ):
        raise PassageError(
            422, "VALIDATION_ERROR", "Baseline evidence must name an exact source revision."
        )
    if any(
        evidence_id not in evidence_ids
        for records in (
            template.facts,
            template.relationships,
            template.equipment,
            template.activities,
            template.order_lines,
            template.deliveries,
            template.planned_site_changes,
            template.movements,
        )
        for record in records
        for evidence_id in record.evidence_ids
    ) or any(
        alias.evidence_id not in evidence_ids
        for entity in template.entities
        for alias in entity.aliases
    ):
        raise PassageError(
            422, "VALIDATION_ERROR", "Baseline records require resolvable source evidence."
        )

    artifact_ids = {original: item.artifact_id for original, item in artifact_bindings.items()}

    def replace(value: Any) -> Any:
        if isinstance(value, UUID):
            if value == original_project_id:
                return project.project_id
            if value in artifact_ids:
                return artifact_ids[value]
            return (
                value
                if original_project_id == project.project_id
                else uuid5(project.project_id, str(value))
            )
        if isinstance(value, dict):
            converted = {replace(key): replace(item) for key, item in value.items()}
            if value.get("project_id") == original_project_id and "world_version" in value:
                converted["world_version"] = project.world_version
            return converted
        if isinstance(value, (list, tuple)):
            return [replace(item) for item in value]
        return value

    payload = replace(template.model_dump())
    payload["project"] = project
    payload["artifacts"] = list(artifact_bindings.values())
    payload["version"]["artifact_revisions"] = {
        item.artifact_id: item.revision for item in artifact_bindings.values()
    }
    return ProjectSnapshot.model_validate(payload)


def _attach(snapshot: ProjectSnapshot, artifact: Artifact) -> None:
    if all(existing.artifact_id != artifact.artifact_id for existing in snapshot.artifacts):
        snapshot.artifacts.append(artifact)
    snapshot.version.artifact_revisions[artifact.artifact_id] = artifact.revision


def _evidence(
    snapshot: ProjectSnapshot,
    artifact: Artifact,
    kind: str,
    locator: EvidenceLocator,
) -> EvidenceReference:
    return EvidenceReference(
        project_id=snapshot.project_id,
        world_version=snapshot.world_version,
        artifact_id=artifact.artifact_id,
        evidence_id=uuid5(
            artifact.artifact_id, f"{artifact.revision}:{kind}:{locator.model_dump_json()}"
        ),
        source_kind=kind,
        source_version=artifact.revision,
        locator=locator,
    )


def _attach_evidence(snapshot: ProjectSnapshot, evidence: EvidenceReference) -> None:
    if all(existing.evidence_id != evidence.evidence_id for existing in snapshot.evidence):
        snapshot.evidence.append(evidence)


def _apply_ifc(
    snapshot: ProjectSnapshot,
    artifact: Artifact,
    content: bytes | None,
    options: IfcOptions,
    storage: LocalArtifactStore,
) -> Artifact:
    storage.initialize()
    with TemporaryDirectory(dir=storage.root) as directory:
        root = Path(directory).resolve()
        path = root / "source.ifc"
        if content is None:
            stored_path = storage.path_for(artifact.sha256)
            if not stored_path.is_file():
                raise unavailable()
            link(stored_path, path)
        else:
            path.write_bytes(content)
        preflight = inspect_registered_ifc(
            root, artifact.sha256, artifact.size_bytes, options.storey_global_id,
            source_path=path,
        )
        if preflight.review_reasons:
            raise ImportReviewRequired(
                snapshot.project_id, " ".join(preflight.review_reasons),
                evidence=[_evidence(snapshot, artifact, "ifc_preflight", WholeArtifact())],
            )
        discovery_limits = [*preflight.coverage_limitations, *preflight.limitations]
        try:
            bindings, mapped_coverage = prepare_ifc_bindings(
                snapshot, preflight, options.entity_bindings,
                declared_complete_storey=options.declared_complete_storey,
            )
        except IfcBindingReview as error:
            raise ImportReviewRequired(
                snapshot.project_id, str(error), candidate_entity_ids=error.entity_ids,
                evidence=[_evidence(snapshot, artifact, "ifc_preflight", WholeArtifact())],
            ) from error
        request = IfcImportInput(
            project_id=snapshot.project_id,
            world_version=snapshot.world_version,
            artifact=artifact,
            source_path=path,
            storey_global_id=preflight.selected_storey_global_id,
            local_origin=options.local_origin or snapshot.project.origin,
            entity_bindings=bindings,
            declared_complete_storey=options.declared_complete_storey and (
                mapped_coverage or not discovery_limits
            ),
        )
        (root / "request.json").write_text(request.model_dump_json(), encoding="utf-8")
        (root / "conversion.json").write_text(
            json.dumps({"allow_partial": not mapped_coverage}), encoding="utf-8",
        )
        run_parser("ifc", root)
        result = GeometryImportResult.model_validate_json((root / "result.json").read_bytes())
        model_path = root / "model.glb"
        if result.manifest is None or not model_path.is_file() or (
            mapped_coverage and result.status != "COMPLETE"
        ):
            raise ImportReviewRequired(
                snapshot.project_id,
                "IFC needs usable geometry for the selected storey and verified planning coverage "
                "for a declared mapped import.",
                evidence=result.evidence,
            )
        with model_path.open("rb") as model:
            glb = register_stream(
                storage,
                project_id=snapshot.project_id,
                world_version=snapshot.world_version,
                kind="GLB",
                filename=f"{artifact.artifact_id}.glb",
                stream=model,
                synthetic=artifact.synthetic,
                source="IFC mesh conversion",
                derived_from_artifact_id=artifact.artifact_id,
            )
    limitations = list(dict.fromkeys([
        *(discovery_limits if not mapped_coverage else []), *result.limitations,
    ]))
    record_ifc_source(snapshot, artifact, preflight, bindings, limitations)
    _attach(snapshot, glb)
    snapshot.geometry = result.manifest.model_copy(update={"model_artifact_id": glb.artifact_id})
    for ref in result.evidence:
        _attach_evidence(snapshot, ref)
    return glb


def _key(value: str) -> str:
    return value.strip().casefold()


def _asset_keys(snapshot: ProjectSnapshot) -> dict[UUID, set[str]]:
    return {
        entity.entity_id: {
            entity.canonical_tag,
            *(alias.external_id for alias in entity.aliases if alias.resolution_status in RESOLVED),
        }
        for entity in snapshot.entities
        if entity.type == "ASSET" and entity.lifecycle_status == "ACTIVE"
    }


def _match_assets(assets: dict[UUID, set[str]], tag: str) -> set[UUID]:
    key = _key(tag)
    return {
        asset_id for asset_id, keys in assets.items() if key in {_key(option) for option in keys}
    }


def _apply_rows(
    snapshot: ProjectSnapshot, artifact: Artifact, content: bytes, sheet: str | None
) -> None:
    seen = set()
    assets = _asset_keys(snapshot)
    for row in purchase_rows(content, artifact.mime_type, sheet):
        locator = _evidence(snapshot, artifact, "purchase_line", row.locator)
        matches = _match_assets(assets, row.asset_tag)
        line_key = _key(row.line_reference)
        existing = [item for item in snapshot.order_lines if _key(item.line_reference) == line_key]
        if len(matches) != 1 or len(existing) > 1 or line_key in seen:
            raise ImportReviewRequired(
                snapshot.project_id,
                "A purchase row requires a unique line and canonical asset match.",
                candidate_entity_ids=tuple(sorted(matches)),
                evidence=[locator],
            )
        seen.add(line_key)
        equipment_id = next(iter(matches))
        if existing:
            previous = existing[0]
            if (
                previous.equipment_id != equipment_id
                or _key(previous.supplier) != _key(row.supplier)
                or _key(previous.order_reference) != _key(row.order_reference)
                or previous.quantity != row.quantity
            ):
                raise ImportReviewRequired(
                    snapshot.project_id,
                    "A purchase row conflicts with a recorded order line.",
                    candidate_entity_ids=tuple(sorted({previous.equipment_id, equipment_id})),
                    evidence=[locator],
                )
            previous.world_version = snapshot.world_version
            previous.evidence_ids = list(
                dict.fromkeys([*previous.evidence_ids, locator.evidence_id])
            )
        else:
            snapshot.order_lines.append(
                PurchaseOrderLine(
                    project_id=snapshot.project_id,
                    world_version=snapshot.world_version,
                    order_line_id=uuid5(snapshot.project_id, f"purchase-line:{line_key}"),
                    order_reference=row.order_reference,
                    line_reference=row.line_reference,
                    equipment_id=equipment_id,
                    supplier=row.supplier,
                    quantity=row.quantity,
                    evidence_ids=[locator.evidence_id],
                )
            )
        _attach_evidence(snapshot, locator)


def _mentions(text: str, identifier: str, *, case_sensitive: bool = False) -> bool:
    return re.search(
        rf"(?<![\w-]){re.escape(identifier)}(?![\w-]|\.[\w])",
        text,
        flags=0 if case_sensitive else re.IGNORECASE,
    ) is not None


def _apply_eta(
    snapshot: ProjectSnapshot,
    artifact: Artifact,
    content: bytes,
    provider: StructuredExtractionProvider | None,
) -> None:
    timestamp = None
    reported_at_locator = None
    if artifact.mime_type == "message/rfc822":
        sources, timestamp, reported_at_locator = email_source(content)
    elif artifact.mime_type == "application/pdf":
        sources = pdf_source(content)
    else:
        raw = content.decode("utf-8-sig")
        if len(raw) > MAX_TEXT_LENGTH:
            raise ValueError("Document exceeds the supported text limit.")
        sources = [TextSource(raw, WholeArtifact(), raw)]

    found = []
    date_mentions = 0
    superseded = any(SUPERSEDED_ESTIMATE.search(source.text) for source in sources)
    for source in sources:
        offset = 0
        for line in source.text.splitlines(keepends=True):
            for match in DATE.finditer(line):
                date_mentions += 1
                if clause := arrival_clause(match):
                    locator = source.locate(offset + match.start(), offset + match.end())
                    found.append(
                        (clause, match, _evidence(snapshot, artifact, "arrival_estimate", locator))
                    )
            offset += len(line)
    if len(found) != 1 or date_mentions != 1 or superseded:
        candidate, source_evidence, usage, status = _suggest_arrival(
            snapshot, artifact, sources, provider
        )
        raise ImportReviewRequired(
            snapshot.project_id,
            "Source evidence must identify one explicit arrival estimate.",
            evidence=source_evidence
            or [item[2] for item in found[:25]]
            or [
                _evidence(snapshot, artifact, "arrival_estimate", WholeArtifact()),
            ],
            extraction_candidate=candidate,
            provider_usage=usage,
            provider_status=status,
        )

    context, date_match, evidence = found[0]
    explicit_lines = [
        line for line in snapshot.order_lines if _mentions(context, line.line_reference)
    ]
    explicit_orders = [
        line for line in snapshot.order_lines if _mentions(context, line.order_reference)
    ]
    known_asset_ids = _asset_keys(snapshot)
    references = AssetReferences(snapshot)
    named_assets = {
        asset_id for tag, asset_ids in references.tags.items()
        if tag and _mentions(context, tag)
        for asset_id in asset_ids
    } | {
        asset_id for guid, asset_ids in references.guids.items()
        if _mentions(context, guid, case_sensitive=True)
        for asset_id in asset_ids
    }
    options = (
        [
            line
            for line in snapshot.order_lines
            if (not explicit_lines or line in explicit_lines)
            and (not explicit_orders or line in explicit_orders)
            and (not named_assets or line.equipment_id in named_assets)
        ]
        if explicit_lines or explicit_orders or named_assets
        else []
    )
    mentioned_order_refs = {_key(line.order_reference) for line in explicit_orders}
    mentioned_line_refs = {_key(line.line_reference) for line in explicit_lines}
    unfamiliar_tags = [
        tag
        for tag in re.findall(r"\bASSET-[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*", context, re.IGNORECASE)
        if not references.match(tag)
    ]
    named_order_ids = {
        _key(value)
        for line in snapshot.order_lines
        for value in (line.line_reference, line.order_reference)
    }
    unfamiliar_purchase_refs = any(
        _key(tag) not in named_order_ids
        for tag in re.findall(r"\bPO-[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*", context, re.IGNORECASE)
    )
    if (
        len(options) != 1
        or options[0].equipment_id not in known_asset_ids
        or unfamiliar_tags
        or unfamiliar_purchase_refs
        or len(mentioned_order_refs) > 1
        or len(mentioned_line_refs) > 1
        or (named_assets and named_assets != {options[0].equipment_id})
    ):
        raise ImportReviewRequired(
            snapshot.project_id,
            "Arrival estimate needs a consistent purchase line and asset match.",
            candidate_entity_ids=tuple(
                sorted(
                    named_assets
                    | {line.equipment_id for line in (*options, *explicit_lines, *explicit_orders)}
                )
            ),
            evidence=[evidence],
        )
    try:
        arrival = read_arrival(date_match, snapshot.project.timezone)
    except ValueError as error:
        raise ImportReviewRequired(
            snapshot.project_id,
            "Arrival timing needs a supported unambiguous date and time.",
            evidence=[evidence],
        ) from error
    line_id = options[0].order_line_id
    recorded_at = artifact.uploaded_at
    source_refs = [evidence]
    if reported_at_locator:
        source_refs.insert(
            0, _evidence(snapshot, artifact, "supplier_reported_at", reported_at_locator)
        )
    existing = [event for event in snapshot.deliveries if event.order_line_id == line_id]
    if any(event.kind == "DELIVERED" for event in existing):
        raise ImportReviewRequired(
            snapshot.project_id,
            "An actual delivery is already recorded for this line.",
            evidence=[evidence],
        )
    issued_at = {
        ref.evidence_id: ref.locator.interval.start
        for ref in snapshot.evidence
        if ref.source_kind == "supplier_issued_instant" and isinstance(ref.locator, TimeLocator)
    }
    latest_issued = max(
        (issued_at[key] for event in existing for key in event.evidence_ids if key in issued_at),
        default=None,
    )
    if timestamp and latest_issued and timestamp < latest_issued:
        raise ImportReviewRequired(
            snapshot.project_id,
            "This supplier message predates a recorded revision.",
            evidence=[evidence],
        )
    if timestamp:
        source_refs.insert(
            0,
            _evidence(
                snapshot,
                artifact,
                "supplier_issued_instant",
                TimeLocator(
                    type="time_interval",
                    interval=TimeInterval(
                        start=timestamp, end=timestamp + timedelta(microseconds=1)
                    ),
                ),
            ),
        )
    evidence_ids = [ref.evidence_id for ref in source_refs]
    same_time = [
        delivery
        for delivery in existing
        if delivery.recorded_at == recorded_at
        or (
            timestamp is not None
            and timestamp in {issued_at.get(key) for key in delivery.evidence_ids}
        )
    ]
    if any(
        delivery.expected_at != arrival.expected_at
        or delivery.expected_interval != arrival.expected_interval
        for delivery in same_time
    ):
        raise ImportReviewRequired(
            snapshot.project_id,
            "Arrival evidence conflicts with an estimate recorded at the same time.",
            candidate_entity_ids=(options[0].equipment_id,),
            evidence=[evidence],
        )
    if same_time:
        same_time[0].world_version = snapshot.world_version
        same_time[0].evidence_ids = list(dict.fromkeys([*same_time[0].evidence_ids, *evidence_ids]))
        for reference in source_refs:
            _attach_evidence(snapshot, reference)
        return
    delivery = DeliveryEvent(
        project_id=snapshot.project_id,
        world_version=snapshot.world_version,
        order_line_id=line_id,
        recorded_at=recorded_at,
        kind="ETA_REVISED" if existing else "ETA_ESTIMATED",
        event_id=uuid5(artifact.artifact_id, f"eta:{line_id}"),
        evidence_ids=evidence_ids,
        expected_at=arrival.expected_at,
        expected_interval=arrival.expected_interval,
    )
    if all(item.event_id != delivery.event_id for item in existing):
        snapshot.deliveries.append(delivery)
    for reference in source_refs:
        _attach_evidence(snapshot, reference)


def _suggest_arrival(
    snapshot: ProjectSnapshot,
    artifact: Artifact,
    sources: list[TextSource],
    provider: StructuredExtractionProvider | None,
) -> tuple[
    ArrivalCandidate | None, list[EvidenceReference], ProviderUsage | None, ProviderStatus | None
]:
    if provider is None or not snapshot.project.synthetic or not artifact.synthetic:
        return None, [], None, None
    try:
        result = provider.extract("\n\n".join(source.text for source in sources), ArrivalCandidate)
    except PassageError:
        return None, [], None, "UNAVAILABLE"
    if result.failure is not None:
        return None, [], result.usage, result.failure
    candidate = result.candidate
    if candidate is None or not candidate.source_quote or not candidate.estimated_arrival:
        return None, [], result.usage, "NO_CANDIDATE"
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", candidate.estimated_arrival):
            date.fromisoformat(candidate.estimated_arrival)
        elif datetime.fromisoformat(candidate.estimated_arrival).utcoffset() is None:
            return None, [], result.usage, "INVALID_RESPONSE"
    except ValueError:
        return None, [], result.usage, "INVALID_RESPONSE"

    quote = candidate.source_quote
    occurrences = [(source, source.text.find(quote)) for source in sources if quote in source.text]
    names = [value for value in (candidate.line_reference, candidate.asset_tag) if value]
    if len(occurrences) != 1 or not names or any(not _mentions(quote, name) for name in names):
        return None, [], result.usage, "INVALID_RESPONSE"
    source, start = occurrences[0]
    if source.text.find(quote, start + len(quote)) >= 0:
        return None, [], result.usage, "INVALID_RESPONSE"
    evidence = _evidence(
        snapshot, artifact, "arrival_estimate_candidate", source.locate(start, start + len(quote))
    )
    return candidate, [evidence], result.usage, "CANDIDATE"
