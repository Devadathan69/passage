from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI

from passage.api.version_diff import get_version_diff, router
from passage.application.errors import PassageError
from passage.application.version_diff import compare_versions
from passage.application.workflow import advance
from passage.contracts.common import Validity
from passage.contracts.evidence import EvidenceReference, WholeArtifact
from passage.contracts.geometry import GeometryManifest, MeshElement, MovementDefinition, Pose
from passage.contracts.schedule import ConstructionActivity, DeliveryEvent, PurchaseOrderLine
from passage.contracts.snapshot import ProjectSnapshot
from passage.contracts.world import CanonicalEntity, Fact, Project, Relationship, WorldVersionRecord

NOW = datetime(2026, 12, 2, tzinfo=UTC)
ASSET, MOVE, INSTALL, CHECK, CONTEXT = (UUID(int=index) for index in range(1, 6))


def _snapshot():
    project_id = uuid4()
    scope = {"project_id": project_id, "world_version": 0}
    return ProjectSnapshot(
        **scope,
        effective_at=NOW,
        version=WorldVersionRecord(**scope, recorded_at=NOW),
        project=Project(
            **scope,
            name="Synthetic world",
            timezone="UTC",
            origin=(0, 0, 0),
            synthetic=True,
            created_at=NOW,
        ),
    )


def _scoped(snapshot):
    return {"project_id": snapshot.project_id, "world_version": snapshot.world_version}


def _evidence(snapshot):
    evidence = EvidenceReference(
        **_scoped(snapshot),
        evidence_id=uuid4(),
        artifact_id=uuid4(),
        source_version=1,
        source_kind="fixture",
        locator=WholeArtifact(),
    )
    snapshot.evidence.append(evidence)
    return evidence.evidence_id


def _entity(snapshot, entity_id, kind="ACTIVITY"):
    snapshot.entities.append(
        CanonicalEntity(
            **_scoped(snapshot),
            entity_id=entity_id,
            display_name=f"Asset {entity_id.int}",
            canonical_tag=str(entity_id),
            type=kind,
            lifecycle_status="ACTIVE",
        )
    )
    if kind == "ACTIVITY":
        snapshot.activities.append(
            ConstructionActivity(
                **_scoped(snapshot),
                activity_id=entity_id,
                calendar="CONTINUOUS_DAY",
                duration_s=3600,
                earliest_start=NOW,
                evidence_ids=[_evidence(snapshot)],
            )
        )


def _edge(snapshot, source, target, kind="PRECEDES", **fields):
    defaults = {"status": "RECORDED", "review_status": "UNREVIEWED", "layer": "PLANNED"}
    relationship = Relationship(
        **_scoped(snapshot),
        relationship_id=uuid4(),
        source_id=source,
        target_id=target,
        type=kind,
        origin="schedule",
        validity=Validity(valid_from=NOW, recorded_at=NOW),
        evidence_ids=[_evidence(snapshot)],
        **(defaults | fields),
    )
    snapshot.relationships.append(relationship)
    return relationship


def _next(snapshot):
    return advance(snapshot).model_copy(deep=True)


def test_revised_eta_follows_recorded_direction_and_preserves_evidence():
    before = _snapshot()
    _entity(before, ASSET, "ASSET")
    for activity in (MOVE, INSTALL, CHECK, CONTEXT):
        _entity(before, activity)
    edge_1 = _edge(before, MOVE, INSTALL)
    edge_2 = _edge(before, CHECK, INSTALL, "REQUIRES")
    _edge(before, CHECK, CONTEXT, "ASSIGNED_TO")
    _edge(before, INSTALL, CONTEXT, "PRECEDES", status="INFERRED", layer="INFERRED")
    _edge(before, CHECK, CONTEXT, "PRECEDES", review_status="REJECTED")

    purchase = PurchaseOrderLine(
        **_scoped(before),
        order_line_id=uuid4(),
        order_reference="PO-01",
        line_reference="1",
        equipment_id=ASSET,
        supplier="Synthetic supplier",
        quantity=1,
        evidence_ids=[_evidence(before)],
    )
    before.order_lines.append(purchase)
    before.movements.append(
        MovementDefinition(
            activity_id=MOVE,
            equipment_id=ASSET,
            floor_id=uuid4(),
            evidence_ids=[_evidence(before)],
            start=Pose(x_m=0, y_m=0, theta_rad=0),
            target=Pose(x_m=1, y_m=1, theta_rad=0),
        )
    )
    after = _next(before)
    eta_evidence = _evidence(after)
    after.deliveries.append(
        DeliveryEvent(
            **_scoped(after),
            event_id=uuid4(),
            order_line_id=purchase.order_line_id,
            kind="ETA_REVISED",
            recorded_at=NOW,
            expected_at=NOW + timedelta(days=7),
            evidence_ids=[eta_evidence],
        )
    )
    result = compare_versions(before, after)

    (change,) = result.changes
    assert (change.kind, change.operation) == ("DELIVERY", "ADDED")
    assert change.after.evidence_ids == [eta_evidence]
    candidates = {item.activity_id: item for item in result.impact_candidates}
    assert set(candidates) == {MOVE, INSTALL, CHECK}
    assert [step.relationship_id for step in candidates[CHECK].path] == [
        edge_1.relationship_id,
        edge_2.relationship_id,
    ]
    assert candidates[CHECK].path[-1].from_id == INSTALL
    assert candidates[CHECK].path[-1].to_id == CHECK
    assert candidates[CHECK].path[-1].evidence_ids == edge_2.evidence_ids
    assert result.recomputation == "FULL"
    assert result.impact_status == "CANDIDATE_REACHABILITY"
    assert not result.causal_cycle_detected


def test_removed_dependency_uses_pre_change_causal_path_and_edge_evidence():
    before = _snapshot()
    for activity in (MOVE, INSTALL, CHECK):
        _entity(before, activity)
    removed = _edge(before, MOVE, INSTALL)
    predecessor = _edge(before, INSTALL, CHECK)
    after = _next(before)
    after.relationships = [item for item in after.relationships if item != removed]
    # Remove downstream edge as well from the new graph by retiring its origin,
    # while keeping its edge record and preserving the historical path.
    next(
        entity for entity in after.entities if entity.entity_id == CHECK
    ).lifecycle_status = "RETIRED"
    result = compare_versions(before, after)
    removed_change = next(change for change in result.changes if change.kind == "RELATIONSHIP")
    assert removed_change.operation == "REMOVED"
    assert removed_change.before.record_ids == [removed.relationship_id]
    assert removed_change.before.evidence_ids == removed.evidence_ids
    old_path = next(
        candidate for candidate in result.impact_candidates if candidate.activity_id == CHECK
    )
    assert old_path.path_world_version == before.world_version
    assert old_path.path[0].relationship_id == predecessor.relationship_id
    assert any(change.operation == "RETIRED" for change in result.changes)


def test_logical_comparison_ignores_order_ids_and_does_not_propagate_arbitrary_property():
    before = _snapshot()
    for activity in (MOVE, INSTALL):
        _entity(before, activity)
    _edge(before, MOVE, INSTALL)
    before.facts.append(
        Fact(
            **_scoped(before),
            fact_id=uuid4(),
            entity_id=MOVE,
            field="paint",
            value="blue",
            layer="PLANNED",
            status="RECORDED",
            review_status="UNREVIEWED",
            validity=Validity(valid_from=NOW, recorded_at=NOW),
            evidence_ids=[_evidence(before)],
        )
    )
    after = _next(before)
    after.activities.reverse()
    after.facts[0].fact_id = uuid4()
    after.facts[0].validity.recorded_at = NOW + timedelta(hours=1)
    after.facts[0].evidence_ids = [_evidence(after)]
    assert compare_versions(before, after).change_count == 0
    after.facts[0].value = "red"
    result = compare_versions(before, after)
    assert result.change_count == 1
    assert result.changes[0].before.value["value"] == "blue"
    assert result.changes[0].after.value["value"] == "red"
    assert not result.impact_candidates


def test_changed_geometry_records_values_and_ignores_render_version_ids():
    before = _snapshot()
    evidence_id = _evidence(before)
    before.geometry = GeometryManifest(
        **_scoped(before),
        model_id=uuid4(),
        geometry_version_id=uuid4(),
        local_origin=(0, 0, 0),
        elements=[
            MeshElement(
                entity_id=ASSET,
                footprint=[(0, 0), (0, 1), (1, 1)],
                z_min=0,
                z_max=2,
                state="PLANNED",
                evidence_ids=[evidence_id],
            )
        ],
    )
    after = _next(before)
    after.geometry.geometry_version_id = uuid4()
    after.geometry.model_artifact_id = uuid4()
    after.geometry.elements[0].mesh_node_ids = ["rendered-node"]
    assert compare_versions(before, after).change_count == 0
    after.geometry.elements[0].z_max = 3
    result = compare_versions(before, after)
    (change,) = result.changes
    assert change.kind == "GEOMETRY_ELEMENT"
    assert change.before.value["z_max"] == 2
    assert change.after.value["z_max"] == 3
    assert change.after.evidence_ids == [evidence_id]


def test_bounded_diff_reports_cycles_truncation_and_large_values():
    before = _snapshot()
    after = _next(before)
    for activity in (MOVE, INSTALL):
        _entity(after, activity)
    _edge(after, MOVE, INSTALL)
    _edge(after, INSTALL, MOVE)
    after.facts.append(
        Fact(
            **_scoped(after),
            fact_id=uuid4(),
            entity_id=MOVE,
            field="note",
            value="a" * 10_000,
            layer="PLANNED",
            status="RECORDED",
            review_status="UNREVIEWED",
            validity=Validity(valid_from=NOW, recorded_at=NOW),
            evidence_ids=[_evidence(after)],
        )
    )
    result = compare_versions(before, after, limit=1)
    assert result.causal_cycle_detected
    assert result.change_count == 7
    assert result.changes_truncated and result.impact_truncated
    assert len(result.changes) == len(result.impact_candidates) == 1
    full = compare_versions(before, after)
    fact_change = next(change for change in full.changes if change.kind == "FACT")
    assert fact_change.after.truncated and fact_change.after.value is None


def test_api_requires_two_versions_and_checks_project_access_before_loading_snapshots():
    before = _snapshot()
    after = _next(before)
    calls = []

    class Store:
        def snapshot(self, project_id, version):
            calls.append((project_id, version))
            if version not in {0, 1}:
                raise PassageError(404, "NOT_FOUND", "World version was not found.")
            return before if version == 0 else after

    class Workflow:
        @contextmanager
        def project(self, project_id, principal):
            if principal != "member":
                raise PassageError(404, "NOT_FOUND", "Project was not found.")
            yield Store()

    app = FastAPI()
    app.include_router(router)
    path = app.openapi()["paths"]["/api/v1/projects/{project_id}/version-diff"]["get"]
    assert {param["name"] for param in path["parameters"] if param["required"]} == {
        "project_id",
        "from_version",
        "to_version",
    }
    with pytest.raises(PassageError, match="Project was not found"):
        get_version_diff(before.project_id, "outsider", Workflow(), 0, 1)
    assert not calls
    with pytest.raises(PassageError, match="World version was not found"):
        get_version_diff(before.project_id, "member", Workflow(), 0, 2)
    calls.clear()
    response = get_version_diff(before.project_id, "member", Workflow(), 0, 1, limit=2)
    assert calls == [(before.project_id, 0), (before.project_id, 1)]
    assert response.from_version == 0
    assert response.to_version == 1
    assert response.change_count == 0
