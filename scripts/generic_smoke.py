"""Verify a clean project's IFC onboarding and scoped schedule through the live API."""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import urlencode

from atlas_smoke import upload, wait_for_job
from smoke import ApiClient, require


def register(api: ApiClient, model: Path, storey: str | None) -> dict:
    project = api.json(
        "/api/v1/projects", {"name": "Independent IFC acceptance", "synthetic": True},
        expected=201,
    )
    prefix = "/api/v1/projects/" + project["project_id"]
    registered = upload(api, prefix, "IFC", model.name, "application/x-step", model.read_bytes())
    model_id = registered["artifact_id"]
    query = "?" + urlencode({"storey_global_id": storey}) if storey else ""
    inspection = api.json(f"{prefix}/artifacts/{model_id}/ifc-preflight{query}")
    require(inspection["artifact_sha256"] == registered["sha256"], "IFC preflight checksum mismatch.")
    require(not inspection["review_reasons"], "IFC preflight requires review.")
    selected = inspection["selected_storey_global_id"]
    require(bool(selected), "A storey is required. Supply its GlobalId with --storey.")

    schedule = (
        b"activity_id,name,start,finish,predecessors\n"
        b"SMOKE-10,Inspect model,2026-12-03T09:00:00Z,2026-12-03T10:00:00Z,\n"
        b"SMOKE-20,Review model,2026-12-03T10:00:00Z,2026-12-03T11:00:00Z,SMOKE-10\n"
    )
    table = upload(api, prefix, "SCHEDULE", "smoke-schedule.csv", "text/csv", schedule)
    table_id = table["artifact_id"]
    request = {
        "expected_world_version": 0,
        "artifact_ids": [table_id, model_id],
        "document_roles": {table_id: "SCHEDULE"},
        "options": {"storey_global_id": selected},
    }
    imported = api.json(prefix + "/imports", request, expected=202)
    job = wait_for_job(api, imported["job_id"])
    snapshot = api.json(prefix + "/snapshot")
    graph = api.json(prefix + "/graph")
    require(snapshot["world_version"] == graph["world_version"] == 1, "Import did not publish one version.")
    require(len(snapshot["activities"]) == 2, "The schedule was not imported.")
    require(any(edge["type"] == "PRECEDES" for edge in snapshot["relationships"]), "The schedule edge is absent.")
    require(bool(snapshot["geometry"]), "No supported mesh was imported.")
    require(not snapshot["geometry"]["coverage_complete"], "Coverage was not declared.")
    require(any(edge["type"] == "LOCATED_IN" for edge in snapshot["relationships"]), "Native containment is absent.")
    require(len(snapshot["entities"]) >= len(inspection["entities"]), "The canonical registry is incomplete.")
    mesh_id = snapshot["geometry"]["model_artifact_id"]
    mesh = next(item for item in snapshot["artifacts"] if item["artifact_id"] == mesh_id)
    mesh_bytes = api.request(f"{prefix}/artifacts/{mesh_id}")
    require(mesh_bytes.startswith(b"glTF"), "The derived artifact is not GLB.")
    require(hashlib.sha256(mesh_bytes).hexdigest() == mesh["sha256"], "The GLB checksum differs from its registration.")

    prior_ids = {entity["entity_id"] for entity in snapshot["entities"]}
    request["expected_world_version"] = 1
    repeated = api.json(prefix + "/imports", request, expected=202)
    wait_for_job(api, repeated["job_id"])
    newer = api.json(prefix + "/snapshot")
    require(newer["world_version"] == 2, "The reimport did not publish its version.")
    require({entity["entity_id"] for entity in newer["entities"]} == prior_ids, "Reimport changed canonical IDs.")
    model_evidence = {ref["evidence_id"] for ref in snapshot["evidence"] if ref["artifact_id"] == model_id}
    return {
        "project_id": snapshot["project_id"], "job_id": job["job_id"],
        "model_sha256": registered["sha256"], "storey_global_id": selected,
        "ifc_schema": inspection["schema_name"], "source_unit": inspection["source_unit"],
        "canonical_entities": len(prior_ids), "native_relationships": len(inspection["relations"]),
        "resolved_native_relationships": sum(
            bool(model_evidence.intersection(edge["evidence_ids"]))
            for edge in snapshot["relationships"]
        ),
        "mesh_elements": len(snapshot["geometry"]["elements"]),
        "coverage_complete": snapshot["geometry"]["coverage_complete"],
        "coverage_limitations": inspection["coverage_limitations"],
        "world_versions_verified": [1, 2],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ifc", type=Path)
    parser.add_argument("--storey", help="IfcBuildingStorey GlobalId")
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    print(json.dumps(register(ApiClient(args.api), args.ifc, args.storey), indent=2))


if __name__ == "__main__":
    main()
