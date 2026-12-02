from datetime import UTC, datetime
from io import BytesIO
from uuid import uuid4

import pymupdf
import pytest
from openpyxl import Workbook

from passage.application.document_inputs import apply_document
from passage.application.inputs import ImportReviewRequired, apply_import, register_bytes
from passage.contracts.common import Validity
from passage.contracts.evidence import EntityLocator, EvidenceReference
from passage.contracts.snapshot import ProjectSnapshot
from passage.contracts.world import CanonicalEntity, EntityAlias, Fact, Project, WorldVersionRecord
from passage.ingestion.identity import match_assets
from passage.intelligence.graph.projection import build_graph, schedule_graph
from passage.storage.local import LocalArtifactStore

NOW = datetime(2026, 12, 2, tzinfo=UTC)
GUID = "1g0BNTjKH1T9Z$Y4BqRj1v"
SCHEDULE = b"""activity_id,name,start,finish,duration_s,predecessors,asset_tag,fixed,milestone,lag_s
ACT-02,Move UPS,2026-12-12T10:00:00+05:30,2026-12-12T12:00:00+05:30,,ACT-01,UPS-001,false,false,90
ACT-01,Receive UPS,2026-12-12T08:00:00+05:30,,7200,,UPS-001,false,false,
ACT-03,Close access,2026-12-14T08:00:00+05:30,,3600,,,true,false,
ACT-04,Ready for commissioning,2026-12-15T08:00:00+05:30,,0,ACT-02,,false,true,
"""
DATASHEET = (
    "Asset tag: SUPPLIER-001\n"
    "Purchase line: PO-34-L1\n"
    "Model: Bench UPS 14\n"
    "Packaged dimensions (L x W x H): 2000 x 1200 x 2100 mm\n"
    "Installed dimensions (L x W x H): 1.8 x 1.0 x 1.9 m\n"
    "Rated voltage: 0.4 kV\n"
)


@pytest.fixture
def snapshot(tmp_path):
    project_id = uuid4()
    scope = {"project_id": project_id, "world_version": 0}
    root = ProjectSnapshot(
        **scope,
        project=Project(
            **scope,
            name="Synthetic equipment test",
            timezone="Asia/Kolkata",
            origin=(0, 0, 0),
            synthetic=True,
            created_at=NOW,
        ),
        version=WorldVersionRecord(**scope, recorded_at=NOW),
        effective_at=NOW,
    )
    equipment = CanonicalEntity(
        **scope,
        entity_id=uuid4(),
        type="ASSET",
        canonical_tag=f"IFC-{GUID}",
        display_name="UPS",
        lifecycle_status="ACTIVE",
    )
    source = register_bytes(
        LocalArtifactStore(tmp_path),
        **scope,
        kind="IFC",
        filename="test.ifc",
        content=b"ISO-10303-21;\n",
        synthetic=True,
    ).model_copy(update={"uploaded_at": NOW})
    evidence = EvidenceReference(
        **scope,
        evidence_id=uuid4(),
        artifact_id=source.artifact_id,
        source_kind="ifc",
        source_version=1,
        locator=EntityLocator(type="entity", entity_id=equipment.entity_id, ifc_global_id=GUID),
    )
    root.artifacts.append(source)
    root.version.artifact_revisions[source.artifact_id] = source.revision
    root.evidence.append(evidence)
    equipment.aliases.append(
        EntityAlias(
            external_system="IFC",
            external_id=GUID,
            evidence_id=evidence.evidence_id,
            resolution_status="EXACT_MATCH",
        )
    )
    root.entities.append(equipment)
    root.facts.append(
        Fact(
            **scope,
            fact_id=uuid4(),
            entity_id=equipment.entity_id,
            field="ifc.Tag",
            value="UPS-001",
            layer="BASELINE",
            status="RECORDED",
            review_status="UNREVIEWED",
            validity=Validity(valid_from=NOW, recorded_at=NOW),
            evidence_ids=[evidence.evidence_id],
        )
    )
    return root


def _source(snapshot, tmp_path, content, name):
    source = register_bytes(
        LocalArtifactStore(tmp_path),
        project_id=snapshot.project_id,
        world_version=snapshot.world_version,
        kind="DOCUMENT",
        filename=name,
        content=content,
        synthetic=True,
    ).model_copy(update={"uploaded_at": NOW})
    snapshot.artifacts.append(source)
    snapshot.version.artifact_revisions[source.artifact_id] = source.revision
    return source


def _import(snapshot, tmp_path, content, name, role, **options):
    artifact = _source(snapshot, tmp_path, content, name)
    apply_document(snapshot, artifact, content, role, **options)
    ProjectSnapshot.model_validate(snapshot.model_dump())
    return artifact


def test_csv_schedule_materializes_tasks_milestone_and_contextual_asset_link(snapshot, tmp_path):
    source = _import(snapshot, tmp_path, SCHEDULE, "schedule.csv", "SCHEDULE")
    entities = {entity.canonical_tag: entity.entity_id for entity in snapshot.entities}
    activities = {activity.activity_id: activity for activity in snapshot.activities}
    assert activities[entities["ACT-01"]].planned.start == datetime(2026, 12, 12, 2, 30, tzinfo=UTC)
    assert activities[entities["ACT-03"]].fixed_finish == datetime(2026, 12, 14, 3, 30, tzinfo=UTC)
    assert activities[entities["ACT-04"]].duration_s == 0
    assert activities[entities["ACT-04"]].earliest_start is not None
    assert any(entity.type == "MILESTONE" for entity in snapshot.entities)

    graph = build_graph(snapshot)
    assert any(
        edge.type == "ASSIGNED_TO"
        and edge.source_id == entities["ACT-02"]
        and edge.target_id == snapshot.entities[0].entity_id
        for edge in graph.relationships
    )
    schedule, issues = schedule_graph(snapshot)
    assert not issues
    assert schedule[entities["ACT-01"]][entities["ACT-02"]]["lag"] == 90
    assert not schedule.has_edge(entities["ACT-02"], entities["ACT-03"])
    ref = next(
        evidence
        for evidence in snapshot.evidence
        if evidence.evidence_id in activities[entities["ACT-02"]].evidence_ids
    )
    assert ref.artifact_id == source.artifact_id
    assert ref.locator.model_dump() == {"type": "row", "row": 2, "sheet": None}

    before = snapshot.model_dump()
    apply_document(snapshot, source, SCHEDULE, "SCHEDULE")
    assert snapshot.model_dump() == before


def test_xlsx_uses_literal_cells_timezone_and_exact_sheet_row(snapshot, tmp_path):
    workbook = Workbook()
    workbook.active.append([2026])
    sheet = workbook.create_sheet("Tasks A")
    header = ["activity_id", "name", "start", "duration_s", "asset_tag"]
    sheet.append(header)
    sheet.append([])
    sheet.append(["001", "Move UPS", datetime(2026, 12, 12, 8, 30), 3600, "UPS-001"])
    workbook.create_sheet("Tasks B").append(header)
    output = BytesIO()
    workbook.save(output)

    with pytest.raises(ValueError, match="Select exactly one"):
        _import(snapshot, tmp_path, output.getvalue(), "schedule.xlsx", "SCHEDULE")
    _import(snapshot, tmp_path, output.getvalue(), "schedule.xlsx", "SCHEDULE", sheet="Tasks A")
    (activity,) = snapshot.activities
    assert activity.planned.start == datetime(2026, 12, 12, 3, tzinfo=UTC)
    assert snapshot.entities[-1].canonical_tag == "001"
    assert snapshot.evidence[-1].locator.model_dump() == {
        "type": "row",
        "row": 3,
        "sheet": "Tasks A",
    }

    sheet["D3"] = "=30*120"
    output = BytesIO()
    workbook.save(output)
    with pytest.raises(ValueError, match="literal cell values"):
        _import(snapshot, tmp_path, output.getvalue(), "formula.xlsx", "SCHEDULE", sheet="Tasks A")


@pytest.mark.parametrize(
    ("start", "suffix", "message"),
    [
        ("2026-12-12", "", "ISO timestamp"),
        ("12/11/2026 10:00", "", "ISO timestamp"),
        ("2026-12-12T10:00:00+05:75", "", "ISO timestamp"),
        ("2026-11-01T01:30", ",America/New_York", "ambiguous"),
        ("2026-03-08T02:30", ",America/New_York", "nonexistent"),
    ],
)
def test_schedule_rejects_ambiguous_or_unsupported_instants(
    snapshot, tmp_path, start, suffix, message
):
    header = "activity_id,name,start,duration_s" + (",timezone" if suffix else "")
    data = f"{header}\nA1,Receive,{start},2{suffix}\n".encode()
    with pytest.raises(ValueError, match=message):
        _import(snapshot, tmp_path, data, "schedule.csv", "SCHEDULE")


def test_predecessor_review_survives_with_actual_csv_locator(snapshot, tmp_path):
    source = SCHEDULE.replace(b",ACT-01,", b",ACT-MISSING,")
    with pytest.raises(ImportReviewRequired, match="predecessor") as missing:
        _import(snapshot, tmp_path, source, "schedule.csv", "SCHEDULE")
    assert missing.value.evidence[0].locator.row == 2


def test_cross_source_purchase_schedule_and_pdf_use_one_asset(snapshot, tmp_path):
    source = (
        "order_reference,line_reference,asset_tag,supplier,quantity,ifc_global_id,model,expected_date,"
        "package_length,package_width,package_height,package_unit,voltage,voltage_unit\n"
        f"PO-34,PO-34-L1,PURCHASE-001,Synthetic,1,{GUID},Bench UPS 14,2026-12-12,2,1.2,2.1,m,400,V\n"
    ).encode()
    equipment = snapshot.entities[0]
    _import(snapshot, tmp_path, source, "purchase.csv", "PROCUREMENT")
    assert snapshot.order_lines[0].equipment_id == equipment.entity_id
    (planned_delivery,) = snapshot.deliveries
    assert planned_delivery.delivered_at is None and planned_delivery.expected_at is None
    assert planned_delivery.expected_interval.start == datetime(2026, 12, 11, 18, 30, tzinfo=UTC)

    with pymupdf.open() as document:
        document.new_page().insert_text((72, 72), "Synthetic example")
        page = document.new_page()
        page.insert_text((72, 72), DATASHEET + "Lateral clearance: 100 mm\n")
        data = document.tobytes()
    artifact = _import(snapshot, tmp_path, data, "vendor.pdf", "DATASHEET")
    (spec,) = snapshot.equipment
    assert spec.entity_id == equipment.entity_id
    assert (spec.length_m, spec.width_m, spec.height_m, spec.lateral_clearance_m) == (
        2,
        1.2,
        2.1,
        0.1,
    )
    facts = {fact.field: fact for fact in snapshot.facts}
    assert facts["datasheet.installed_length"].value == 1.8
    voltage = facts["datasheet.voltage"]
    assert (
        voltage.raw_value,
        voltage.source_unit,
        voltage.normalized_si_value,
        voltage.si_unit,
    ) == (
        "0.4",
        "kV",
        400,
        "V",
    )
    pdf_evidence = {
        ref.evidence_id: ref for ref in snapshot.evidence if ref.artifact_id == artifact.artifact_id
    }
    assert set(spec.evidence_ids) <= set(pdf_evidence)
    assert {ref.locator.page for ref in pdf_evidence.values()} == {2}

    _import(
        snapshot,
        tmp_path,
        SCHEDULE.replace(b"UPS-001", b"SUPPLIER-001"),
        "schedule.csv",
        "SCHEDULE",
    )
    assert (
        match_assets(snapshot, "purchase-001")
        == match_assets(snapshot, "UPS-001")
        == (equipment.entity_id,)
    )
    assert all(
        rel.target_id == equipment.entity_id
        for rel in snapshot.relationships
        if rel.type == "ASSIGNED_TO"
    )


def test_text_datasheet_keeps_literal_spans_and_requires_clearance_for_envelope(snapshot, tmp_path):
    text = "Synthetic document\n" + DATASHEET.replace("SUPPLIER-001", "UPS-001").replace(
        "Purchase line: PO-34-L1\n", ""
    )
    source = _import(snapshot, tmp_path, text.encode(), "specification.txt", "DATASHEET")
    assert not snapshot.equipment
    voltage = next(fact for fact in snapshot.facts if fact.field == "datasheet.voltage")
    ref = next(ref for ref in snapshot.evidence if ref.evidence_id == voltage.evidence_ids[0])
    assert ref.artifact_id == source.artifact_id
    assert text[ref.locator.start : ref.locator.end] == "Rated voltage: 0.4 kV"


def test_ambiguous_tag_and_model_only_never_resolve_asset(snapshot, tmp_path):
    original = snapshot.entities[0]
    clone = original.model_copy(
        update={"entity_id": uuid4(), "canonical_tag": "Other", "aliases": []}
    )
    snapshot.entities.append(clone)
    snapshot.facts.append(
        snapshot.facts[0].model_copy(update={"entity_id": clone.entity_id, "fact_id": uuid4()})
    )
    assert match_assets(snapshot, "UPS") == ()
    assert match_assets(snapshot, "Bench UPS 14") == ()
    assert match_assets(snapshot, GUID.swapcase(), ifc_global_id=True) == ()
    assert match_assets(snapshot, GUID, ifc_global_id=True) == (original.entity_id,)

    data = (
        DATASHEET.replace("SUPPLIER-001", "UPS-001")
        .replace("Purchase line: PO-34-L1\n", "")
        .encode()
    )
    with pytest.raises(ImportReviewRequired, match="unique canonical asset") as ambiguous:
        _import(snapshot, tmp_path, data, "specification.txt", "DATASHEET")
    assert ambiguous.value.candidate_entity_ids == tuple(
        sorted((original.entity_id, clone.entity_id))
    )
    assert ambiguous.value.evidence[0].locator.type == "text_span"


def test_unreadable_pdf_and_conflicting_envelope_require_review(snapshot, tmp_path):
    with pymupdf.open() as document:
        document.new_page()
        blank = document.tobytes()
    with pytest.raises(ImportReviewRequired, match="selectable text"):
        _import(snapshot, tmp_path, blank, "no-text.pdf", "DATASHEET")

    text = DATASHEET.replace("SUPPLIER-001", "UPS-001").replace("Purchase line: PO-34-L1\n", "")
    text += "Lateral clearance: 100 mm\n"
    _import(snapshot, tmp_path, text.encode(), "vendor.txt", "DATASHEET")
    with pytest.raises(ImportReviewRequired, match="conflict"):
        _import(
            snapshot, tmp_path, text.replace("2000", "3000").encode(), "updated.txt", "DATASHEET"
        )
    assert snapshot.equipment[0].length_m == 2


def test_explicit_connectivity_retains_source_direction(snapshot, tmp_path):
    original = snapshot.entities[0]
    other = original.model_copy(
        update={"entity_id": uuid4(), "canonical_tag": "UPS-002", "aliases": []}
    )
    snapshot.entities.append(other)
    content = b"source_tag,target_tag\nUPS-001,UPS-002\n"
    _import(snapshot, tmp_path, content, "connectivity.csv", "CONNECTIVITY")
    (relationship,) = snapshot.relationships
    assert relationship.type == "CONNECTS_TO"
    assert (relationship.source_id, relationship.target_id) == (original.entity_id, other.entity_id)
    assert relationship.attributes == {"direction": "SOURCE_TO_TARGET"}
    assert snapshot.evidence[-1].locator.row == 2


def test_datasheet_model_conflict_cites_both_sources(snapshot, tmp_path):
    order = (
        "order_reference,line_reference,asset_tag,supplier,quantity,model\n"
        "PO-34,PO-34-L1,UPS-001,Synthetic,1,Bench UPS 99\n"
    ).encode()
    purchase = _import(snapshot, tmp_path, order, "purchase.csv", "PROCUREMENT")
    text = DATASHEET.encode()
    spec = _source(snapshot, tmp_path, text, "datasheet.txt")
    with pytest.raises(ImportReviewRequired, match="model conflicts") as mismatch:
        apply_document(snapshot, spec, text, "DATASHEET")
    assert {ref.artifact_id for ref in mismatch.value.evidence} == {
        purchase.artifact_id,
        spec.artifact_id,
    }
    assert mismatch.value.candidate_entity_ids == (snapshot.entities[0].entity_id,)


def test_eta_does_not_override_conflicting_ifc_tag(snapshot, tmp_path):
    from passage.contracts.schedule import PurchaseOrderLine

    other_id = uuid4()
    scope = {"project_id": snapshot.project_id, "world_version": snapshot.world_version}
    evidence_ids = [snapshot.evidence[0].evidence_id]
    snapshot.entities.append(CanonicalEntity(
        **scope, entity_id=other_id, canonical_tag="Other asset", display_name="Other asset",
        lifecycle_status="ACTIVE", type="ASSET",
    ))
    snapshot.order_lines.append(PurchaseOrderLine(
        **scope, order_line_id=uuid4(), order_reference="PO-99", line_reference="PO-99-L1",
        equipment_id=other_id, supplier="Test supplier", quantity=1, evidence_ids=evidence_ids,
    ))
    storage = LocalArtifactStore(tmp_path)
    content = b"Estimated arrival for PO-99-L1 UPS-001 is 2026-12-12T08:00:00+05:30.\n"
    source = register_bytes(
        storage, **scope, kind="DOCUMENT", filename="revision.txt",
        content=content, synthetic=True,
    )
    with pytest.raises(ImportReviewRequired, match="consistent purchase line") as error:
        apply_import(snapshot, source, content, role="ETA_UPDATE")
    assert set(error.value.candidate_entity_ids) == {other_id, snapshot.entities[0].entity_id}
    assert not snapshot.deliveries
