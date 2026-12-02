"""Exact, project-scoped matching for document asset references."""

from collections import defaultdict
from uuid import UUID

from passage.contracts.snapshot import ProjectSnapshot

RESOLVED = {"EXACT_MATCH", "HUMAN_REVIEWED"}


def reference_key(text: str) -> str:
    return text.strip().casefold()


class AssetReferences:
    """Index active asset IDs, tags and evidence-backed aliases for a batch of records."""

    def __init__(self, snapshot: ProjectSnapshot):
        self.tags: dict[str, set[UUID]] = defaultdict(set)
        self.guids: dict[str, set[UUID]] = defaultdict(set)
        evidence_ids = {
            ref.evidence_id for ref in snapshot.evidence if ref.project_id == snapshot.project_id
        }
        assets = {
            entity.entity_id: entity
            for entity in snapshot.entities
            if entity.project_id == snapshot.project_id
            and entity.type == "ASSET"
            and entity.lifecycle_status == "ACTIVE"
        }
        for entity_id, entity in assets.items():
            self.add_tag(entity.canonical_tag, entity_id)
            self.add_tag(str(entity_id), entity_id)
            for alias in entity.aliases:
                if alias.resolution_status not in RESOLVED or alias.evidence_id not in evidence_ids:
                    continue
                if reference_key(alias.external_system) == "ifc":
                    self.guids[alias.external_id].add(entity_id)
                else:
                    self.add_tag(alias.external_id, entity_id)
        for fact in snapshot.facts:
            if (
                fact.entity_id in assets
                and fact.project_id == snapshot.project_id
                and fact.field == "ifc.Tag"
                and fact.status in {"RECORDED", "HUMAN_REVIEWED"}
                and fact.review_status != "REJECTED"
                and isinstance(fact.value, str)
                and evidence_ids.intersection(fact.evidence_ids)
            ):
                self.add_tag(fact.value, fact.entity_id)

    def add_tag(self, tag: str, entity_id: UUID) -> None:
        self.tags[reference_key(tag)].add(entity_id)

    def match(self, reference: str, *, ifc_global_id: bool = False) -> tuple[UUID, ...]:
        guids = self.guids.get(reference.strip(), set())
        tags = set() if ifc_global_id else self.tags.get(reference_key(reference), set())
        return tuple(sorted(guids | tags))


def match_assets(
    snapshot: ProjectSnapshot, reference: str, *, ifc_global_id: bool = False
) -> tuple[UUID, ...]:
    """Resolve explicit references without conflating display names or model numbers."""
    return AssetReferences(snapshot).match(reference, ifc_global_id=ifc_global_id)
