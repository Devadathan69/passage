"""Prepare project-scoped IFC identities and native source records for an import draft."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid5

from passage.contracts.common import Validity
from passage.contracts.evidence import Artifact, EntityLocator, EvidenceReference
from passage.contracts.snapshot import ProjectSnapshot
from passage.contracts.world import CanonicalEntity, EntityAlias, Fact, Relationship
from passage.ingestion.native import run_parser
from passage.intelligence.bim.preflight import IfcPreflight
from passage.intelligence.support import identity, scope
from passage.storage.validation import validate_artifact

IFC_RESOLVED = {"EXACT_MATCH", "HUMAN_REVIEWED"}


class IfcBindingReview(Exception):
    def __init__(self, message: str, *entity_ids: UUID) -> None:
        super().__init__(message)
        self.entity_ids = entity_ids


def discover_ifc(content: bytes, *, storey_global_id: str | None = None) -> IfcPreflight:
    """Inspect source bytes without publishing any model or identity changes."""
    validate_artifact("source.ifc", "IFC", content)
    with TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "source.ifc").write_bytes(content)
        return inspect_registered_ifc(
            root,
            hashlib.sha256(content).hexdigest(),
            len(content),
            storey_global_id,
        )


def inspect_registered_ifc(
    root: Path,
    sha256: str,
    size_bytes: int,
    storey_global_id: str | None,
    *,
    source_path: Path | None = None,
) -> IfcPreflight:
    request = {"sha256": sha256, "size_bytes": size_bytes, "storey_global_id": storey_global_id}
    if source_path is not None:
        request["source_path"] = str(source_path.resolve())
    (root / "preflight.json").write_text(json.dumps(request), encoding="utf-8")
    run_parser("ifc_preflight", root)
    return IfcPreflight.model_validate_json((root / "result.json").read_bytes())


def prepare_ifc_bindings(
    draft: ProjectSnapshot,
    preflight: IfcPreflight,
    explicit: dict[str, UUID],
    *,
    declared_complete_storey: bool,
) -> tuple[dict[str, UUID], bool]:
    """Resolve exact, case-sensitive GlobalIds without using a name or tag as identity."""
    entities = {entity.entity_id: entity for entity in draft.entities}
    candidates = {candidate.global_id: candidate for candidate in preflight.entities}
    tag_owners = {entity.canonical_tag.casefold(): entity.entity_id for entity in draft.entities}
    known = {}
    unresolved = defaultdict(set)
    namespaces = set()
    entity_global_ids = defaultdict(set)
    for entity in draft.entities:
        for alias in entity.aliases:
            if alias.external_system.casefold() != "ifc":
                continue
            gid = alias.external_id
            if alias.resolution_status not in IFC_RESOLVED:
                if alias.resolution_status == "CANDIDATE":
                    unresolved[gid].add(entity.entity_id)
                continue
            if entity.type == "PROJECT":
                namespaces.add(gid)
            assigned = known.setdefault(gid, entity.entity_id)
            if assigned != entity.entity_id:
                raise IfcBindingReview(
                    "An IFC GlobalId has multiple canonical bindings.",
                    assigned,
                    entity.entity_id,
                )
            entity_global_ids[entity.entity_id].add(gid)
    if namespaces - {preflight.project_global_id}:
        raise IfcBindingReview("The IFC belongs to a different model project namespace.")
    if draft.geometry and not namespaces and not known.keys() & candidates.keys():
        raise IfcBindingReview(
            "The IFC does not match the existing model namespace or its bindings."
        )
    for gid, entity_id in explicit.items():
        entity = entities.get(entity_id)
        if (
            gid not in candidates
            or entity is None
            or entity.lifecycle_status != "ACTIVE"
            or known.get(gid, entity_id) != entity_id
            or entity_global_ids[entity_id] - {gid}
        ):
            raise IfcBindingReview(
                "An explicit IFC binding does not match an active product and canonical identity.",
                *(item for item in {known.get(gid), entity_id} if item in entities),
            )
        known[gid] = entity_id
    if len(set(known.values())) != len(known):
        raise IfcBindingReview("Multiple IFC products map to the same canonical entity.")

    products = [item for item in preflight.entities if item.planning_role is not None]
    # A curated storey can be declared using bindings already in the registry.
    # Generic revisions keep the more restrictive coverage policy.
    mapped_coverage = declared_complete_storey and bool(products) and all(
        item.global_id in known
        and known[item.global_id] != identity(draft.project_id, "ifc", item.global_id)
        for item in products
    )

    prior_classes = {
        record.entity_id: record.value for record in draft.facts if record.field == "ifc.Class"
    }
    prior_tag_owners = defaultdict(set)
    for record in draft.facts:
        if record.field == "ifc.Tag" and isinstance(record.value, str):
            prior_tag_owners[record.value].add(record.entity_id)
    bindings = {}
    selected_existing = {known[gid] for gid in known.keys() & candidates.keys()}
    # Another storey in the same IFC may intentionally introduce more objects and reuse labels.
    revising_selected_storey = preflight.selected_storey_global_id in known
    for gid, candidate in candidates.items():
        if gid in unresolved and gid not in known:
            raise IfcBindingReview(
                "An IFC GlobalId already has a pending canonical identity match.",
                *sorted(unresolved[gid]),
            )
        if gid in known:
            entity_id = known[gid]
            entity = entities[entity_id]
            if (
                entity.lifecycle_status != "ACTIVE"
                or (not mapped_coverage and entity.type != candidate.canonical_type)
                or prior_classes.get(entity_id, candidate.ifc_class) != candidate.ifc_class
            ):
                raise IfcBindingReview(
                    "The current IFC class or lifecycle conflicts with the existing identity.",
                    entity_id,
                )
        else:
            entity_id = identity(draft.project_id, "ifc", gid)
            if entity_id in entities:
                raise IfcBindingReview(
                    "An IFC identity collides with an existing canonical entity.",
                    entity_id,
                )
            if owner := tag_owners.get(_canonical_tag(entity_id).casefold()):
                raise IfcBindingReview(
                    "An IFC canonical tag conflicts with an existing identity.", owner
                )
            if revising_selected_storey and candidate.tag:
                displaced = prior_tag_owners[candidate.tag] - selected_existing
                if displaced:
                    raise IfcBindingReview(
                        "A different GlobalId now uses a tag from a prior IFC identity.",
                        *sorted(displaced),
                    )
        bindings[gid] = entity_id
    return bindings, mapped_coverage


def _canonical_tag(entity_id: UUID) -> str:
    return f"IFC-{entity_id.hex}"


def record_ifc_source(
    draft: ProjectSnapshot,
    artifact: Artifact,
    preflight: IfcPreflight,
    bindings: dict[str, UUID],
    limitations: list[str],
) -> None:
    """Publish model-source entities, provenance, properties and contextual edges in the draft."""
    by_id = {entity.entity_id: entity for entity in draft.entities}
    evidence = {record.evidence_id: record for record in draft.evidence}
    validity = Validity(
        valid_from=draft.effective_at,
        recorded_at=draft.version.recorded_at,
    )

    def reference(kind: str, entity_id: UUID, global_id: str) -> EvidenceReference:
        locator = EntityLocator(type="entity", entity_id=entity_id, ifc_global_id=global_id)
        record = EvidenceReference(
            **scope(draft),
            evidence_id=uuid5(
                artifact.artifact_id,
                f"{artifact.revision}:{kind}:{locator.model_dump_json()}",
            ),
            artifact_id=artifact.artifact_id,
            source_kind=kind,
            locator=locator,
            source_version=artifact.revision,
        )
        return evidence.setdefault(record.evidence_id, record)

    facts = {}

    def fact(entity_id, field, value, refs, *, key=None, source_unit=None, value_m=None):
        fact_id = identity(draft.project_id, "ifc-fact", entity_id, field, key)
        facts[fact_id] = Fact(
            **scope(draft),
            entity_id=entity_id,
            fact_id=fact_id,
            field=field,
            value=value,
            raw_value=value,
            source_unit=source_unit,
            normalized_si_value=value_m,
            si_unit="m" if value_m is not None else None,
            layer="BASELINE",
            status="RECORDED",
            review_status="UNREVIEWED",
            validity=validity,
            evidence_ids=[ref.evidence_id for ref in refs],
        )

    for candidate in preflight.entities:
        gid = candidate.global_id
        entity_id = bindings[gid]
        ref = reference("ifc_entity", entity_id, gid)
        entity = by_id.get(entity_id)
        if entity is None:
            entity = CanonicalEntity(
                **scope(draft),
                entity_id=entity_id,
                type=candidate.canonical_type,
                canonical_tag=_canonical_tag(entity_id),
                display_name=candidate.name or candidate.tag or f"{candidate.ifc_class} {gid}",
                lifecycle_status="ACTIVE",
            )
            draft.entities.append(entity)
        if not any(
            alias.external_system.casefold() == "ifc"
            and alias.external_id == gid
            and alias.resolution_status in IFC_RESOLVED
            for alias in entity.aliases
        ):
            entity.world_version = draft.world_version
            entity.aliases.append(
                EntityAlias(
                    external_system="IFC",
                    external_id=gid,
                    evidence_id=ref.evidence_id,
                    resolution_status="EXACT_MATCH",
                )
            )
        fact(entity_id, "ifc.Class", candidate.ifc_class, (ref,))
        if candidate.tag is not None:
            fact(entity_id, "ifc.Tag", candidate.tag, (ref,))
        if candidate.name is not None:
            fact(entity_id, "ifc.Name", candidate.name, (ref,))
        if gid == preflight.selected_storey_global_id:
            fact(entity_id, "ifc.import.limitations", limitations, (ref,))

    for prop in preflight.properties:
        entity_id = bindings[prop.entity_global_id]
        rel_ref = reference("ifc_property_assignment", entity_id, prop.relationship_global_id)
        prop_ref = reference("ifc_property_definition", entity_id, prop.definition_global_id)
        fact(
            entity_id,
            f"ifc.property.{prop.set_name}.{prop.name}",
            prop.value,
            (prop_ref, rel_ref),
            key=(prop.relationship_global_id, prop.definition_global_id, prop.step_id),
            source_unit=prop.source_unit,
            value_m=prop.value_m,
        )

    relationships = {}
    for edge in preflight.relations:
        source_id = bindings[edge.source_global_id]
        target_id = bindings[edge.target_global_id]
        ref = reference("ifc_relationship", source_id, edge.global_id)
        provenance = [ref.evidence_id]
        for endpoint, owner_ids in (
            (source_id, edge.source_port_owner_global_ids),
            (target_id, edge.target_port_owner_global_ids),
        ):
            provenance.extend(
                reference("ifc_port_ownership", endpoint, owner_id).evidence_id
                for owner_id in owner_ids
            )
        record = Relationship(
            **scope(draft),
            source_id=source_id,
            target_id=target_id,
            type=edge.type,
            relationship_id=identity(
                draft.project_id, "ifc-rel", edge.global_id, source_id, target_id
            ),
            layer="BASELINE",
            status="RECORDED",
            review_status="UNREVIEWED",
            origin="IFC",
            validity=validity,
            evidence_ids=provenance,
            attributes=edge.model_dump(
                include={
                    "global_id",
                    "ifc_class",
                    "source_port_global_id",
                    "target_port_global_id",
                    "source_port_owner_global_ids",
                    "target_port_owner_global_ids",
                    "direction",
                },
                exclude_none=True,
                exclude_defaults=True,
            ),
        )
        relationships[record.relationship_id] = record
    # The imported model is the selected source view. Prior claims remain in saved snapshots.
    draft.facts = [
        item
        for item in draft.facts
        if not (
            item.field.startswith("ifc.")
            and any(
                evidence[ref].source_kind
                in {
                    "ifc_entity",
                    "ifc_property_definition",
                }
                for ref in item.evidence_ids
                if ref in evidence
            )
        )
    ] + list(facts.values())
    draft.relationships = [
        item
        for item in draft.relationships
        if not (
            item.origin == "IFC"
            and any(
                ref in evidence and evidence[ref].source_kind == "ifc_relationship"
                for ref in item.evidence_ids
            )
        )
    ] + list(relationships.values())
    draft.evidence = list(evidence.values())
