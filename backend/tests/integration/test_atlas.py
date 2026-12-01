import hashlib
from pathlib import Path

from passage.contracts.snapshot import AtlasFixture

ATLAS = Path(__file__).resolve().parents[3] / "data/atlas"


def test_atlas_links_all_inputs_to_synthetic_evidence():
    atlas = AtlasFixture.model_validate_json((ATLAS / "starter.json").read_text(encoding="utf-8"))
    snapshot = atlas.snapshot
    evidence = {item.evidence_id: item for item in snapshot.evidence + atlas.incoming_evidence}
    artifacts = {item.artifact_id: item for item in snapshot.artifacts + atlas.incoming_artifacts}
    assert snapshot.project.synthetic and atlas.synthetic
    assert snapshot.geometry is None
    for artifact in artifacts.values():
        data = (ATLAS / "sources" / artifact.file_name).read_bytes()
        assert artifact.synthetic
        assert artifact.sha256 == hashlib.sha256(data).hexdigest()
        assert artifact.size_bytes == len(data)
    for reference in evidence.values():
        artifact = artifacts[reference.artifact_id]
        assert artifact.revision == reference.source_version

    entities = {entity.entity_id: entity for entity in snapshot.entities}
    equipment = snapshot.equipment[0]
    assert entities[equipment.entity_id].canonical_tag == "ASSET-UPS-01"
    assert (equipment.length_m, equipment.width_m, equipment.height_m) == (2.0, 1.2, 2.1)
    assert equipment.lateral_clearance_m == 0.10
    order = snapshot.order_lines[0]
    assert order.equipment_id == equipment.entity_id
    for relation in snapshot.relationships:
        assert {relation.source_id, relation.target_id} <= entities.keys()
        assert {entities[relation.source_id].canonical_tag, entities[relation.target_id].canonical_tag} != {
            "MOVE-UPS", "CLOSE-PARTITION"
        }
    for item in [
        *snapshot.equipment, *snapshot.order_lines, *snapshot.activities, *snapshot.relationships,
        *snapshot.planned_site_changes, *snapshot.deliveries, *atlas.incoming_delivery_events,
    ]:
        assert set(item.evidence_ids) <= evidence.keys()

    closure = snapshot.planned_site_changes[0]
    assert (closure.opening_before_m, closure.opening_after_m) == (1.6, 0.9)
    original_eta = snapshot.deliveries[0]
    revised_eta = atlas.incoming_delivery_events[0]
    assert original_eta.order_line_id == order.order_line_id == revised_eta.order_line_id
    assert original_eta.expected_at < closure.effective_at < revised_eta.expected_interval.start
    assert original_eta.delivered_at is None and revised_eta.delivered_at is None
