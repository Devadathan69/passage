from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import SecretStr

from passage.application.errors import PassageError
from passage.application.inputs import (
    ImportReviewRequired,
    apply_import,
    read_artifact,
    rebind_baseline,
    register_bytes,
)
from passage.contracts.snapshot import AtlasFixture
from passage.providers import ProviderUsage, StructuredExtraction
from passage.providers.gemini import GeminiExtractionProvider
from passage.storage.local import LocalArtifactStore

ATLAS = Path(__file__).resolve().parents[3] / "data" / "atlas"


@pytest.fixture
def atlas():
    return AtlasFixture.model_validate_json((ATLAS / "starter.json").read_bytes()).snapshot


def register(storage, project, filename, content, kind="DOCUMENT"):
    return register_bytes(
        storage,
        project_id=project.project_id,
        world_version=project.world_version,
        kind=kind,
        filename=filename,
        content=content,
        synthetic=True,
    )


def test_artifact_transfer_and_digest_guard_after_reopening(atlas, tmp_path):
    storage = LocalArtifactStore(tmp_path)
    content = (ATLAS / "ifc" / "atlas.ifc").read_bytes()
    artifact = register(storage, atlas.project, "atlas.ifc", content, "IFC")
    assert artifact.mime_type == "application/x-step"
    assert read_artifact(LocalArtifactStore(tmp_path), artifact) == content
    assert artifact.size_bytes == len(content)

    with pytest.raises(PassageError, match="filename"):
        register(storage, atlas.project, "../atlas.ifc", content, "IFC")
    with pytest.raises(PassageError, match="content"):
        register(storage, atlas.project, "invalid.ifc", b"not an IFC", "IFC")
    with pytest.raises(PassageError, match="kind"):
        register(storage, atlas.project, "atlas.ifc", content, "DOCUMENT")

    (tmp_path / artifact.sha256[:2] / artifact.sha256).write_bytes(bytes(len(content)))
    with pytest.raises(PassageError, match="unavailable"):
        read_artifact(LocalArtifactStore(tmp_path), artifact)


def test_baseline_remaps_references_and_requires_matching_uploaded_bytes(atlas, tmp_path):
    local = LocalArtifactStore(tmp_path)
    target = atlas.project.model_copy(update={"project_id": uuid4(), "world_version": 1})
    uploads = {
        source.artifact_id: register(
            local,
            target,
            source.file_name,
            (ATLAS / "sources" / source.file_name).read_bytes(),
            source.kind,
        )
        for source in atlas.artifacts
    }
    for uploaded in uploads.values():
        assert read_artifact(local, uploaded)
    baseline = rebind_baseline(atlas, target, uploads)
    assert baseline.project == target
    assert baseline.world_version == baseline.version.world_version == 1
    assert set(baseline.version.artifact_revisions) == {
        upload.artifact_id for upload in uploads.values()
    }
    assert {e.artifact_id for e in baseline.evidence} <= set(baseline.version.artifact_revisions)
    assert baseline.order_lines[0].equipment_id == baseline.equipment[0].entity_id
    assert baseline.equipment[0].entity_id != atlas.equipment[0].entity_id
    assert all(item.project_id == target.project_id for item in baseline.entities)

    original_id, valid = next(iter(uploads.items()))
    bad = valid.model_copy(update={"sha256": "0" * 64})
    with pytest.raises(PassageError, match="must match"):
        rebind_baseline(atlas, target, {**uploads, original_id: bad})


def test_csv_source_lifts_purchase_line_row_into_canonical_asset(atlas, tmp_path):
    content = (ATLAS / "sources" / "purchase-order.csv").read_bytes()
    source = register(LocalArtifactStore(tmp_path), atlas.project, "purchase-order.csv", content)
    revised = apply_import(atlas, source, content).snapshot
    assert revised.order_lines[0].equipment_id == atlas.equipment[0].entity_id
    assert revised.order_lines[0].evidence_ids != atlas.order_lines[0].evidence_ids
    assert revised.evidence[-1].locator.model_dump() == {"type": "row", "row": 2, "sheet": None}


def test_csv_identity_conflict_requests_review_without_mutating_snapshot(atlas, tmp_path):
    content = (ATLAS / "sources" / "purchase-order.csv").read_bytes().replace(b",1", b",2")
    source = register(LocalArtifactStore(tmp_path), atlas.project, "updated-po.csv", content)
    with pytest.raises(ImportReviewRequired) as captured:
        apply_import(atlas, source, content)
    assert atlas.order_lines[0].quantity == 1
    assert captured.value.candidate_entity_ids == (atlas.equipment[0].entity_id,)
    assert captured.value.evidence[0].locator.row == 2


def test_email_revised_estimate_preserves_day_precision_and_raw_source_span(atlas, tmp_path):
    content = (ATLAS / "sources" / "supplier-eta-revised.eml").read_bytes()
    source = register(LocalArtifactStore(tmp_path), atlas.project, "revised.eml", content, "EMAIL")
    revised = apply_import(atlas, source, content).snapshot

    assert atlas.deliveries[-1].expected_at == datetime(2026, 12, 12, 2, 30, tzinfo=UTC)
    estimate = revised.deliveries[-1]
    assert estimate.kind == "ETA_REVISED"
    assert estimate.delivered_at is None and estimate.expected_at is None
    assert estimate.expected_interval.start == datetime(2026, 12, 18, 18, 30, tzinfo=UTC)
    assert estimate.expected_interval.end == datetime(2026, 12, 19, 18, 30, tzinfo=UTC)
    assert estimate.order_line_id == atlas.order_lines[0].order_line_id
    assert estimate.recorded_at == source.uploaded_at
    heading = revised.evidence[-2].locator
    assert content.decode()[heading.start : heading.end].startswith("Date: Sat, 05 Dec 2026")
    span = revised.evidence[-1].locator
    assert content.decode()[span.start : span.end] == "19 December 2026"

    again = apply_import(revised, source, content).snapshot
    assert again.deliveries == revised.deliveries
    assert again.evidence == revised.evidence


def test_email_original_estimate_preserves_time_and_stale_issue_requires_review(atlas, tmp_path):
    storage = LocalArtifactStore(tmp_path)
    original = (ATLAS / "sources" / "supplier-eta-original.eml").read_bytes()
    revised = (ATLAS / "sources" / "supplier-eta-revised.eml").read_bytes()
    original_source = register(storage, atlas.project, "original.eml", original, "EMAIL")
    revised_source = register(storage, atlas.project, "revised.eml", revised, "EMAIL")

    draft = apply_import(atlas, original_source, original).snapshot
    initial_event = draft.deliveries[-1]
    assert initial_event.expected_at == datetime(2026, 12, 12, 2, 30, tzinfo=UTC)
    assert initial_event.recorded_at == original_source.uploaded_at
    issued = next(ref for ref in draft.evidence if ref.source_kind == "supplier_issued_instant")
    assert issued.locator.interval.start < initial_event.expected_at
    assert issued.evidence_id in initial_event.evidence_ids

    updated = apply_import(draft, revised_source, revised).snapshot
    late_upload = original_source.model_copy(
        update={
            "uploaded_at": revised_source.uploaded_at + timedelta(seconds=1),
            "artifact_id": uuid4(),
        }
    )
    with pytest.raises(ImportReviewRequired, match="predates a recorded revision"):
        apply_import(updated, late_upload, original)


def test_email_mismatched_asset_requires_review(atlas, tmp_path):
    content = (
        (ATLAS / "sources" / "supplier-eta-revised.eml")
        .read_bytes()
        .replace(
            b"ASSET-UPS-01",
            b"ASSET-UNKNOWN-99",
        )
    )
    source = register(
        LocalArtifactStore(tmp_path), atlas.project, "ambiguous.eml", content, "EMAIL"
    )
    with pytest.raises(ImportReviewRequired) as captured:
        apply_import(atlas, source, content)
    assert captured.value.evidence[0].artifact_id == source.artifact_id
    assert len(atlas.deliveries) == 1


@pytest.mark.parametrize("use_stored_bindings", [False, True])
def test_ifc_import_generates_registered_glb_for_same_equipment(atlas, tmp_path, use_stored_bindings):
    import ifcopenshell
    from ifcopenshell.guid import new

    from benchmarks.atlas import atlas_model

    fixture, _, config = atlas_model()
    draft = fixture.snapshot
    storage = LocalArtifactStore(tmp_path)
    content = (ATLAS / "ifc" / "atlas.ifc").read_bytes()
    if use_stored_bindings:
        model = ifcopenshell.file.from_string(content.decode())
        model.create_entity(
            "IfcBuildingStorey", GlobalId=new(), Name="Unrelated storey", CompositionType="ELEMENT",
        )
        content = model.to_string().encode()
    source = register(storage, draft.project, "atlas.ifc", content, "IFC")
    options = {
        "storey_global_id": config["storey_global_id"],
        "declared_complete_storey": True,
        "entity_bindings": {
            config["global_ids"][entity.canonical_tag]: str(entity.entity_id)
            for entity in draft.entities
            if entity.canonical_tag in config["global_ids"]
        },
    }
    if use_stored_bindings:
        del options["entity_bindings"]

    result = apply_import(draft, source, content, options, storage=storage)
    geometry = result.snapshot.geometry
    (glb,) = result.artifacts
    assert geometry.coverage_complete
    assert geometry.model_artifact_id == glb.artifact_id
    assert glb.derived_from_artifact_id == source.artifact_id
    assert read_artifact(storage, glb).startswith(b"glTF")
    assert any(
        feature.entity_id == atlas.equipment[0].entity_id
        and feature.ifc_global_id == config["global_ids"]["ASSET-UPS-01"]
        for feature in geometry.elements
    )


def test_workbook_purchase_evidence_cites_sheet_and_row(atlas, tmp_path):
    from io import BytesIO

    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Purchases"
    for line in (ATLAS / "sources" / "purchase-order.csv").read_text().splitlines():
        sheet.append(line.split(","))
    data = BytesIO()
    workbook.save(data)
    content = data.getvalue()
    source = register(LocalArtifactStore(tmp_path), atlas.project, "purchase.xlsx", content)
    result = apply_import(atlas, source, content).snapshot
    assert result.evidence[-1].locator.model_dump() == {
        "type": "row",
        "row": 2,
        "sheet": "Purchases",
    }


def test_text_pdf_estimate_cites_actual_page(atlas, tmp_path):
    import pymupdf

    with pymupdf.open() as document:
        document.new_page()
        page = document.new_page()
        page.insert_text((72, 72), "ETA for PO-042-L3 is 2026-12-18T08:00:00+05:30.")
        content = document.tobytes()
    source = register(LocalArtifactStore(tmp_path), atlas.project, "estimate.pdf", content)
    result = apply_import(atlas, source, content).snapshot
    assert result.evidence[-1].locator.model_dump() == {"type": "page", "page": 2}
    assert result.deliveries[-1].expected_at == datetime(2026, 12, 18, 2, 30, tzinfo=UTC)


def test_provider_candidate_is_review_only_and_cites_a_literal_quote(atlas, tmp_path):
    content = b"Supplier advises PO-042-L3 will be arriving on December 20th, 2026."
    source = register(LocalArtifactStore(tmp_path), atlas.project, "supplier.txt", content)

    class Provider:
        def extract(self, text, schema):
            return StructuredExtraction(
                schema(
                    estimated_arrival="2026-12-20",
                    line_reference="PO-042-L3",
                    asset_tag="",
                    source_quote=text,
                ),
                ProviderUsage("gemini", "gemini-test", 1.0, 25, 18, 43),
            )

    with pytest.raises(ImportReviewRequired) as captured:
        apply_import(atlas, source, content, provider=Provider())
    result = captured.value
    assert result.extraction_candidate.estimated_arrival == "2026-12-20"
    assert result.provider_usage.input_tokens == 25
    assert result.provider_status == "CANDIDATE"
    assert result.evidence[0].locator.start == 0
    assert result.evidence[0].locator.end == len(content)
    assert len(atlas.deliveries) == 1


def test_gemini_model_path_cannot_override_fixed_api_host():
    with pytest.raises(PassageError, match="unavailable"):
        GeminiExtractionProvider(SecretStr("test-only"), "gemini-../../replacement")


def test_reviewed_inputs_change_engine_result_without_switching_projects(tmp_path):
    from benchmarks.atlas import atlas_model
    from passage.contracts.snapshot import AnalysisScope
    from passage.intelligence.pipeline import run_analysis

    fixture, _, _ = atlas_model()
    snapshot = fixture.snapshot
    storage = LocalArtifactStore(tmp_path)
    original = (ATLAS / "sources" / "supplier-eta-revised.eml").read_bytes()
    earlier = original.replace(b"19 December", b"12 December")
    results = []
    for data in (original, earlier):
        source = register(storage, snapshot.project, "supplier.eml", data, "EMAIL")
        draft = snapshot.model_copy(deep=True)
        draft.version.recorded_at = source.uploaded_at
        updated = apply_import(draft, source, data).snapshot
        scope = AnalysisScope(
            project_id=updated.project_id,
            world_version=updated.world_version,
            effective_at=updated.deliveries[-1].recorded_at,
        )
        results.append(run_analysis(updated, scope))
    assert results[0].impact.status == "INFEASIBLE_IN_MODEL"
    assert results[1].impact.status == "FEASIBLE_IN_MODEL"
    assert all(result.proof_ids for result in results)


def test_gemini_adapter_enforces_schema_and_records_provider_usage(monkeypatch):
    import json

    from passage.application.inputs import ArrivalCandidate

    class Response:
        status = 200

        def read(self, limit):
            assert limit == 65537
            return json.dumps(
                {
                    "modelVersion": "gemini-demo-version",
                    "usageMetadata": {
                        "promptTokenCount": 12,
                        "candidatesTokenCount": 16,
                        "totalTokenCount": 28,
                    },
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {
                                                "estimated_arrival": "2026-12-19",
                                                "line_reference": "PO-042-L3",
                                                "asset_tag": "",
                                                "source_quote": "PO-042-L3 may arrive December 19th",
                                            }
                                        )
                                    }
                                ]
                            },
                        }
                    ],
                }
            ).encode()

    class Connection:
        def __init__(self, host, timeout):
            assert host == "generativelanguage.googleapis.com"
            assert timeout == 15

        def request(self, method, path, payload, headers):
            assert method == "POST"
            assert path == "/v1beta/models/gemini-demo:generateContent"
            assert headers["x-goog-api-key"] == "unit-test-only"
            assert json.loads(payload)["generationConfig"]["responseMimeType"] == "application/json"

        def getresponse(self):
            return Response()

        def close(self):
            pass

    monkeypatch.setattr("passage.providers.gemini.HTTPSConnection", Connection)
    provider = GeminiExtractionProvider(SecretStr("unit-test-only"), "gemini-demo")
    result = provider.extract("PO-042-L3 may arrive December 19th", ArrivalCandidate)
    assert result.candidate.line_reference == "PO-042-L3"
    assert result.usage.model_id == "gemini-demo-version"
    assert result.usage.total_tokens == 28


@pytest.mark.parametrize(
    ("response_status", "payload", "provider_status", "tokens"),
    [
        (503, b"provider error details", "UNAVAILABLE", None),
        (200, b"invalid provider JSON", "INVALID_RESPONSE", None),
        (
            200,
            b'{"usageMetadata":{"totalTokenCount":12},"candidates":[{"finishReason":"STOP"}]}',
            "INVALID_RESPONSE",
            12,
        ),
    ],
)
def test_gemini_failures_preserve_sanitized_review_status(
    atlas, tmp_path, monkeypatch, response_status, payload, provider_status, tokens
):
    class Response:
        status = response_status

        def read(self, limit):
            return payload

    class Connection:
        def __init__(self, host, timeout):
            pass

        def request(self, method, path, body, headers):
            pass

        def getresponse(self):
            return Response()

        def close(self):
            pass

    monkeypatch.setattr("passage.providers.gemini.HTTPSConnection", Connection)
    provider = GeminiExtractionProvider(SecretStr("unit-test-only"), "gemini-demo")
    content = b"Arrival estimate remains unclear."
    source = register(LocalArtifactStore(tmp_path), atlas.project, "supplier.txt", content)
    with pytest.raises(ImportReviewRequired) as captured:
        apply_import(atlas, source, content, provider=provider)
    result = captured.value
    assert result.provider_status == provider_status
    assert result.provider_usage.model_id == "gemini-demo"
    assert result.provider_usage.total_tokens == tokens
    assert result.extraction_candidate is None
    assert str(result) == "Source evidence must identify one explicit arrival estimate."


@pytest.mark.parametrize(
    "statement",
    [
        "ETA for PO-042-L3 is not 19 December 2026.",
        "The expected date for the next ETA update for PO-042-L3 is 19 December 2026.",
        "ETA for PO-042-L3 is 19 December 2026 at 8:30 pm.",
        "ETA for PO-042-L3 is 19 December 2026 if the carrier confirms.",
        "ETA for PO-042-L3 is 2026-12-19T08:30:00.1234567Z.",
        "ETA for PO-042-L3 is 2026-12-19T08:30:00+05:75.",
        "ETA is 19 December 2026. PO-042-L3 was discussed separately.",
        "> ETA for PO-042-L3 is 19 December 2026.",
    ],
)
def test_uncertain_or_unsupported_eta_requires_review(atlas, tmp_path, statement):
    content = statement.encode()
    item = register(LocalArtifactStore(tmp_path), atlas.project, "update.txt", content)
    with pytest.raises(ImportReviewRequired):
        apply_import(atlas, item, content)
    assert len(atlas.deliveries) == 1


def test_affirmative_eta_keeps_fractional_utc_time(atlas, tmp_path):
    content = b"ETA for PO-042-L3 is 2026-12-19T08:30:00.1Z."
    item = register(LocalArtifactStore(tmp_path), atlas.project, "update.txt", content)
    draft = apply_import(atlas, item, content).snapshot
    assert draft.deliveries[-1].expected_at == datetime(2026, 12, 19, 8, 30, 0, 100000, UTC)


def test_eta_requires_consistent_explicit_order_and_line(atlas, tmp_path):
    other = atlas.order_lines[0].model_copy(
        update={
            "order_reference": "PO-043",
            "line_reference": "PO-043-L1",
            "order_line_id": uuid4(),
        }
    )
    atlas.order_lines.append(other)
    content = b"ETA for PO-043 and PO-042-L3 is 19 December 2026."
    item = register(LocalArtifactStore(tmp_path), atlas.project, "update.txt", content)
    with pytest.raises(ImportReviewRequired, match="consistent purchase line"):
        apply_import(atlas, item, content)


@pytest.mark.parametrize("statement", [
    "Original ETA for PO-042-L3 is 2026-12-08.",
    "ETA for PO-042-L3 is 2026-12-08. This estimate was withdrawn.",
    "ETA for PO-042-L3 is 2026-12-08. Correction: the equipment will arrive on 2026-12-19.",
])
def test_superseded_or_conflicting_claims_stay_in_review(atlas, tmp_path, statement):
    content = statement.encode()
    item = register(LocalArtifactStore(tmp_path), atlas.project, "update.txt", content)
    with pytest.raises(ImportReviewRequired):
        apply_import(atlas, item, content)
    assert len(atlas.deliveries) == 1
