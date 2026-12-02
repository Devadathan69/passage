from datetime import UTC, datetime
from uuid import uuid4

import ifcopenshell
import ifcopenshell.guid
import pytest

from passage.application.ifc_bootstrap import discover_ifc
from passage.application.inputs import (
    ImportReviewRequired,
    apply_import,
    read_artifact,
    register_bytes,
)
from passage.application.workflow import advance
from passage.contracts.geometry import EquipmentSpecification, MotionPlanningInput, Pose
from passage.contracts.snapshot import ProjectSnapshot
from passage.contracts.world import Project, WorldVersionRecord
from passage.intelligence.graph.projection import build_graph
from passage.intelligence.spatial.planner import plan_move
from passage.storage.local import LocalArtifactStore


@pytest.fixture
def model_source():
    model = ifcopenshell.file(schema="IFC4")
    create = model.create_entity

    def root(ifc_class, **values):
        return create(ifc_class, GlobalId=ifcopenshell.guid.new(), **values)

    zero = create("IfcCartesianPoint", (0.0, 0.0, 0.0))
    axis = create("IfcAxis2Placement3D", zero)
    context = create("IfcGeometricRepresentationContext", None, "Model", 3, 1e-6, axis)
    length_unit = create("IfcSIUnit", UnitType="LENGTHUNIT", Prefix="MILLI", Name="METRE")
    project = root(
        "IfcProject",
        Name="Mechanical building",
        RepresentationContexts=[context],
        UnitsInContext=create("IfcUnitAssignment", [length_unit]),
    )
    storey = root("IfcBuildingStorey", Name="Lower", CompositionType="ELEMENT")
    root("IfcRelAggregates", RelatingObject=project, RelatedObjects=[storey])

    def body(x, y, height):
        profile = create("IfcRectangleProfileDef", "AREA", None, None, x, y)
        solid = create(
            "IfcExtrudedAreaSolid", profile, axis, create("IfcDirection", (0.0, 0.0, 1.0)), height
        )
        shape = create("IfcShapeRepresentation", context, "Body", "SweptSolid", [solid])
        return create("IfcProductDefinitionShape", None, None, [shape])

    slab = root(
        "IfcSlab",
        Name="Lower slab",
        PredefinedType="FLOOR",
        Representation=body(8000.0, 6000.0, 200.0),
    )
    pump = root(
        "IfcPump", Name="Factory pump", Tag="PUMP-07", Representation=body(900.0, 700.0, 800.0)
    )
    boiler = root(
        "IfcBoiler", Name="Boiler", Tag="BOIL-03", Representation=body(700.0, 600.0, 1100.0)
    )
    rel = root(
        "IfcRelContainedInSpatialStructure",
        RelatingStructure=storey,
        RelatedElements=[slab, pump, boiler],
    )
    system = root("IfcSystem", Name="Water heating")
    group = root("IfcRelAssignsToGroup", RelatingGroup=system, RelatedObjects=[pump, boiler])

    outlet = root("IfcDistributionPort", FlowDirection="SOURCE")
    inlet = root("IfcDistributionPort", FlowDirection="SINK")
    root("IfcRelNests", RelatingObject=pump, RelatedObjects=[outlet])
    root("IfcRelNests", RelatingObject=boiler, RelatedObjects=[inlet])
    wiring = root("IfcRelConnectsPorts", RelatingPort=inlet, RelatedPort=outlet)

    property_set = root(
        "IfcPropertySet",
        Name="UnitDetails",
        HasProperties=[
            create("IfcPropertySingleValue", "Width", None, create("IfcLengthMeasure", 900.0)),
            create("IfcPropertySingleValue", "Stage", None, create("IfcInteger", 2)),
        ],
    )
    property_assignment = root(
        "IfcRelDefinesByProperties",
        RelatedObjects=[pump],
        RelatingPropertyDefinition=property_set,
    )
    return model, {
        "project": project,
        "storey": storey,
        "slab": slab,
        "pump": pump,
        "boiler": boiler,
        "rel": rel,
        "system": system,
        "group": group,
        "wiring": wiring,
        "outlet": outlet,
        "inlet": inlet,
        "property_set": property_set,
        "property_assignment": property_assignment,
    }


def clean_project():
    now = datetime.now(UTC)
    scope = {"project_id": uuid4(), "world_version": 0}
    return ProjectSnapshot(
        **scope,
        effective_at=now,
        project=Project(
            **scope,
            name="Import validation",
            timezone="UTC",
            origin=(0, 0, 0),
            synthetic=True,
            created_at=now,
        ),
        version=WorldVersionRecord(**scope, recorded_at=now),
    )


def load(draft, model, storage, **options):
    content = model.to_string().encode()
    artifact = register_bytes(
        storage,
        project_id=draft.project_id,
        world_version=draft.world_version,
        kind="IFC",
        filename="mechanical.ifc",
        content=content,
        synthetic=True,
    )
    return apply_import(draft, artifact, content, options, storage=storage)


def bindings(snapshot):
    return {
        alias.external_id: entity.entity_id
        for entity in snapshot.entities
        for alias in entity.aliases
        if alias.external_system == "IFC"
    }


def test_fresh_ifc_generates_view_mesh_and_native_graph(model_source, tmp_path):
    model, source = model_source
    content = model.to_string().encode()
    preflight = discover_ifc(content)
    assert preflight.schema_name == "IFC4"
    assert preflight.source_unit == "MILLIMETRE"
    assert preflight.selected_storey_global_id == source["storey"].GlobalId
    assert not preflight.review_reasons
    assert next(
        item for item in preflight.entities if item.global_id == source["pump"].GlobalId
    ).parent_global_ids == sorted((source["storey"].GlobalId, source["system"].GlobalId))

    storage = LocalArtifactStore(tmp_path)
    result = load(clean_project(), model, storage)
    snapshot = result.snapshot
    ids = bindings(snapshot)
    pump_id, boiler_id, storey_id = (
        ids[source[key].GlobalId] for key in ("pump", "boiler", "storey")
    )
    assert snapshot.geometry.coverage_complete is False
    assert snapshot.geometry.model_to_world[0][0] == 0.001
    assert read_artifact(storage, result.artifacts[0]).startswith(b"glTF")
    pump = next(e for e in snapshot.geometry.elements if e.entity_id == pump_id)
    assert pump.planning_role == "OBSTACLE"
    assert pump.z_max - pump.z_min == pytest.approx(0.8)
    assert pump.mesh_node_ids == [f"ifc-{source['pump'].GlobalId}"]

    references = {item.evidence_id: item for item in snapshot.evidence}
    projected = build_graph(snapshot)
    assert all(ident in projected.node_ids for ident in (pump_id, boiler_id, storey_id))
    edges = projected.relationships
    assert any(
        (edge.type, edge.source_id, edge.target_id) == ("LOCATED_IN", pump_id, storey_id)
        and references[edge.evidence_ids[0]].locator.ifc_global_id == source["rel"].GlobalId
        for edge in edges
    )
    assert any(
        (edge.type, edge.source_id, edge.target_id)
        == ("PART_OF", pump_id, ids[source["system"].GlobalId])
        and references[edge.evidence_ids[0]].locator.ifc_global_id == source["group"].GlobalId
        for edge in edges
    )
    connection = next(edge for edge in edges if edge.type == "CONNECTS_TO")
    assert (connection.source_id, connection.target_id) == (pump_id, boiler_id)
    assert connection.attributes["source_port_global_id"] == source["outlet"].GlobalId
    assert connection.attributes["direction"] == "SOURCE_TO_SINK"
    assert references[connection.evidence_ids[0]].locator.ifc_global_id == source["wiring"].GlobalId

    width = next(fact for fact in snapshot.facts if fact.field == "ifc.property.UnitDetails.Width")
    assert width.entity_id == pump_id
    assert width.raw_value == 900.0 and width.source_unit == "MILLIMETRE"
    assert width.normalized_si_value == pytest.approx(0.9) and width.si_unit == "m"
    assert {references[ref].locator.ifc_global_id for ref in width.evidence_ids} == {
        source["property_set"].GlobalId,
        source["property_assignment"].GlobalId,
    }
    stage = next(fact for fact in snapshot.facts if fact.field == "ifc.property.UnitDetails.Stage")
    assert type(stage.value) is int and stage.value == 2


def test_revision_preserves_identities_and_project_isolation(model_source, tmp_path):
    model, source = model_source
    storage = LocalArtifactStore(tmp_path)
    first = load(clean_project(), model, storage).snapshot
    again = load(advance(first), model, storage).snapshot
    assert bindings(first) == bindings(again)
    assert len(first.entities) == len(again.entities)
    assert len(first.relationships) == len(again.relationships)
    assert first.geometry.geometry_version_id == again.geometry.geometry_version_id

    source["pump"].Representation.Representations[0].Items[0].Depth = 950.0
    source["pump"].Name = "Model label changed"
    revised = load(advance(again), model, storage).snapshot
    assert bindings(revised) == bindings(first)
    assert revised.geometry.geometry_version_id != first.geometry.geometry_version_id
    assert any(f.field == "ifc.Name" and f.value == "Model label changed" for f in revised.facts)
    assert not any(f.field == "ifc.Name" and f.value == "Factory pump" for f in revised.facts)
    other = load(clean_project(), model, storage).snapshot
    assert bindings(other).keys() == bindings(first).keys()
    assert set(bindings(other).values()).isdisjoint(bindings(first).values())


def test_storey_choice_and_conflicting_namespaces_require_review(model_source, tmp_path):
    model, source = model_source
    extra = model.create_entity("IfcBuildingStorey", GlobalId=ifcopenshell.guid.new(), Name="Upper")
    preflight = discover_ifc(model.to_string().encode())
    assert preflight.review_reasons and len(preflight.storeys) == 2

    storage = LocalArtifactStore(tmp_path)
    draft = clean_project()
    with pytest.raises(ImportReviewRequired, match="Select exactly one"):
        load(draft, model, storage)
    assert not draft.entities and draft.geometry is None

    lower = load(draft, model, storage, storey_global_id=source["storey"].GlobalId).snapshot
    assert extra.GlobalId not in bindings(lower)
    assert source["pump"].GlobalId in bindings(lower)
    source["project"].GlobalId = ifcopenshell.guid.new()
    with pytest.raises(ImportReviewRequired, match="namespace"):
        load(advance(lower), model, storage, storey_global_id=source["storey"].GlobalId)


def test_duplicate_and_replacement_globalids_require_review(model_source, tmp_path):
    model, source = model_source
    storage = LocalArtifactStore(tmp_path)
    draft = clean_project()
    first = load(draft, model, storage).snapshot
    source["pump"].GlobalId = source["slab"].GlobalId
    with pytest.raises(ImportReviewRequired, match="duplicate GlobalIds"):
        load(advance(first), model, storage)
    source["pump"].GlobalId = ifcopenshell.guid.new()
    with pytest.raises(ImportReviewRequired, match="tag from a prior IFC identity"):
        load(advance(first), model, storage)


def test_coverage_requires_declaration_and_all_collision_elements(model_source, tmp_path):
    model, source = model_source
    storage = LocalArtifactStore(tmp_path)
    approved = load(clean_project(), model, storage, declared_complete_storey=True).snapshot
    assert approved.geometry.coverage_complete

    # A represented obstacle outside the selected site's explicit decomposition cannot be assumed clear.
    source["rel"].RelatedElements = [source["slab"], source["pump"]]
    partial = load(advance(approved), model, storage, declared_complete_storey=True).snapshot
    assert not partial.geometry.coverage_complete
    reasons = next(fact.value for fact in partial.facts if fact.field == "ifc.import.limitations")
    assert any("every modeled element accounted for" in reason for reason in reasons)
    geometry = partial.geometry
    outcome = plan_move(
        MotionPlanningInput(
            project_id=partial.project_id,
            world_version=partial.world_version,
            equipment=EquipmentSpecification(
                project_id=partial.project_id,
                world_version=partial.world_version,
                entity_id=bindings(partial)[source["pump"].GlobalId],
                envelope_version_id=uuid4(),
                width_m=1,
                length_m=1,
                height_m=1,
                lateral_clearance_m=0,
                evidence_ids=geometry.elements[0].evidence_ids,
            ),
            geometry=geometry,
            effective_at=partial.effective_at,
            start=Pose(x_m=0, y_m=0, theta_rad=0),
            target=Pose(x_m=1, y_m=1, theta_rad=0),
            traversable_floor=geometry.elements[0].footprint,
            uncertainty_margin_m=0,
            vertical_limit_m=3,
            resolution_m=0.2,
            rotation_step_rad=0.1,
            time_limit_s=1,
            evidence=partial.evidence,
        )
    )
    assert outcome.status == "INCONCLUSIVE"


def test_missing_geometry_keeps_semantics_but_never_completes_coverage(model_source, tmp_path):
    model, source = model_source
    source["boiler"].Representation = None
    content = model.to_string().encode()
    preflight = discover_ifc(content)
    assert any("no declared geometric representation" in reason for reason in preflight.limitations)
    result = load(
        clean_project(), model, LocalArtifactStore(tmp_path), declared_complete_storey=True
    )
    assert source["boiler"].GlobalId in bindings(result.snapshot)
    assert not result.snapshot.geometry.coverage_complete
    assert all(
        element.ifc_global_id != source["boiler"].GlobalId
        for element in result.snapshot.geometry.elements
    )
