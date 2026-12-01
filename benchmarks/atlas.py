"""Assemble the synthetic Atlas inputs in memory, independently of platform services."""

import hashlib
import json
from pathlib import Path

from passage.contracts.evidence import Artifact, EvidenceReference, TextSpan
from passage.contracts.geometry import IfcImportInput, MovementDefinition
from passage.contracts.snapshot import AtlasFixture
from passage.contracts.world import CanonicalEntity, EntityAlias
from passage.intelligence.bim import parse_ifc
from passage.intelligence.support import identity, scope

ROOT = Path(__file__).resolve().parents[1]
ATLAS = ROOT / "data/atlas"


def atlas_model():
    fixture = AtlasFixture.model_validate_json((ATLAS / "starter.json").read_bytes())
    snapshot = fixture.snapshot
    tags = {e.canonical_tag: e for e in snapshot.entities}
    for tag in ("FLOOR-01", "WALL-PLANT", "CRATE-01"):
        entity = CanonicalEntity(
            **scope(snapshot),
            entity_id=identity(snapshot.project_id, tag),
            canonical_tag=tag,
            display_name=tag,
            lifecycle_status="ACTIVE",
            type="OBSTACLE" if tag == "CRATE-01" else "ELEMENT",
        )
        tags[tag] = entity
        snapshot.entities.append(entity)

    def source(path, kind, mime):
        data = path.read_bytes()
        artifact = Artifact(
            **scope(snapshot),
            artifact_id=identity(snapshot.project_id, path.name),
            kind=kind,
            file_name=path.name,
            sha256=hashlib.sha256(data).hexdigest(),
            size_bytes=len(data),
            mime_type=mime,
            source="Project Atlas synthetic model",
            revision=1,
            uploaded_at=snapshot.project.created_at,
            synthetic=True,
        )
        snapshot.artifacts.append(artifact)
        snapshot.version.artifact_revisions[artifact.artifact_id] = 1
        return artifact

    path = ATLAS / "ifc/atlas.ifc"
    config_path = ATLAS / "ifc/model-inputs.json"
    raw = config_path.read_text(encoding="utf-8")
    config = json.loads(raw)
    config_art = source(config_path, "DOCUMENT", "application/json")
    config_ref = EvidenceReference(
        **scope(snapshot),
        evidence_id=identity(snapshot.project_id, config_art.sha256),
        artifact_id=config_art.artifact_id,
        locator=TextSpan(type="text_span", start=0, end=len(raw)),
        source_kind="movement_definition",
        source_version=1,
    )
    bindings = {gid: tags[tag].entity_id for tag, gid in config["global_ids"].items()}
    result = parse_ifc(
        IfcImportInput(
            **scope(snapshot),
            source_path=path,
            artifact=source(path, "IFC", "application/x-step"),
            entity_bindings=bindings,
            storey_global_id=config["storey_global_id"],
            declared_complete_storey=config["declared_complete_storey"],
        )
    )
    if result.status != "COMPLETE":
        raise ValueError(result.limitations)
    snapshot.geometry = result.manifest
    snapshot.evidence.extend([*result.evidence, config_ref])
    for ref in result.evidence:
        record = next(e for e in snapshot.entities if e.entity_id == ref.locator.entity_id)
        record.aliases.append(
            EntityAlias(
                external_system="IFC",
                external_id=ref.locator.ifc_global_id,
                evidence_id=ref.evidence_id,
                resolution_status="EXACT_MATCH",
            )
        )
    move = config["movement"]
    snapshot.movements = [
        MovementDefinition(
            activity_id=tags[move["activity"]].entity_id,
            equipment_id=tags[move["equipment"]].entity_id,
            floor_id=tags[move["floor"]].entity_id,
            start=move["start"],
            target=move["target"],
            vertical_limit_m=move["vertical_limit_m"],
            evidence_ids=[config_ref.evidence_id],
        )
    ]
    return fixture, result, config
