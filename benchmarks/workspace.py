"""Export a reproducible, read-only Atlas replay made from the same public engines."""

import argparse
import json
from datetime import timedelta
from pathlib import Path

from passage.contracts.analysis import (
    AccessWindowInput,
    PermittedChange,
    RecoveryInput,
    RecoveryScenario,
    ScenarioChange,
)
from passage.contracts.common import TimeInterval
from passage.contracts.snapshot import AnalysisScope, ProjectSnapshot
from passage.contracts.world import ProjectEvent
from passage.intelligence.graph import build_graph
from passage.intelligence.pipeline import run_analysis
from passage.intelligence.recovery import evaluate_recovery
from passage.intelligence.spatial import find_access_windows, plan_move
from passage.intelligence.spatial.state import (
    geometry_at,
    motion_input,
    state_boundaries,
)
from passage.intelligence.support import identity, scope
from passage.intelligence.temporal import arrival_for
from passage.intelligence.temporal.scheduling import DATE

from .atlas import ATLAS, ROOT, atlas_model


def amended_snapshot(fixture):
    """Materialize a separate synthetic version from the incoming source record."""
    s = fixture.snapshot.model_copy(deep=True)
    event = fixture.incoming_delivery_events[0]
    s.world_version += 1
    s.project.world_version = s.world_version
    s.geometry.world_version = s.world_version
    s.artifacts.extend(
        a.model_copy(update={"world_version": s.world_version})
        for a in fixture.incoming_artifacts
    )
    s.evidence.extend(
        e.model_copy(update={"world_version": s.world_version})
        for e in fixture.incoming_evidence
    )
    s.deliveries.append(event.model_copy(update={"world_version": s.world_version}))
    s.version = s.version.model_copy(
        update={
            "parent_version": fixture.snapshot.world_version,
            "recorded_at": event.recorded_at,
            "world_version": s.world_version,
            "event_ids": [event.event_id],
            "artifact_revisions": {a.artifact_id: a.revision for a in s.artifacts},
        }
    )
    s.effective_at = event.recorded_at
    s.events.append(
        ProjectEvent(
            **scope(s),
            event_id=event.event_id,
            sequence=1,
            kind="ETA_REVISED",
            effective_at=event.recorded_at,
            recorded_at=event.recorded_at,
            source="synthetic supplier email",
            layer="PLANNED",
            evidence_ids=event.evidence_ids,
            payload=event.model_dump(mode="json"),
            idempotency_key=str(event.event_id),
        )
    )
    return ProjectSnapshot.model_validate(s.model_dump())


def recovery_request(snapshot, config):
    m = snapshot.movements[0]
    g = snapshot.planned_site_changes[0]
    case_specs = []
    for key, kind, uid, field in [
        ("expedite", "UPDATE_ETA", m.equipment_id, "expected_at"),
        ("postpone_partition", "RESCHEDULE_ACTIVITY", g.activity_id, "start"),
    ]:
        lo, hi = config["scenario_bounds"][key]
        bounds = PermittedChange(
            entity_id=uid,
            kind=kind,
            window=TimeInterval(start=lo, end=hi),
            evidence_ids=m.evidence_ids,
        )
        chosen = lo if kind == "UPDATE_ETA" else hi
        c = ScenarioChange(
            kind=kind,
            entity_id=uid,
            parameters={field: chosen},
            evidence_ids=m.evidence_ids,
        )
        case_specs.append(
            (
                bounds,
                RecoveryScenario(
                    **scope(snapshot),
                    scenario_id=identity(snapshot.project_id, key),
                    review_status="REVIEW_REQUIRED",
                    parent_version=snapshot.world_version,
                    changes=[c],
                ),
            )
        )
    return RecoveryInput(
        **scope(snapshot),
        snapshot=snapshot,
        scenarios=[x[1] for x in case_specs],
        allowed_actions=[x[0].kind for x in case_specs],
        permitted_windows=[x[0] for x in case_specs],
        objective=["project_finish", "schedule_disruption"],
    )


def replay(*, width=None, closure=None, arrival=None):
    fixture, imported, config = atlas_model()
    baseline = fixture.snapshot
    revised = amended_snapshot(fixture)
    extra_sources = {}
    if any(value is not None for value in (width, closure, arrival)):
        # CLI overrides are hypothetical edits to the comparison branch. Original sources stay intact.
        edits = {
            k: str(v)
            for k, v in {
                "width_m": width,
                "closure": closure,
                "arrival": arrival,
            }.items()
            if v is not None
        }
        import hashlib

        from passage.contracts.evidence import (
            Artifact,
            EvidenceReference,
            WholeArtifact,
        )

        content = json.dumps(edits, sort_keys=True)
        art = Artifact(
            **scope(revised),
            artifact_id=identity(revised.project_id, content),
            kind="DOCUMENT",
            file_name="hypothetical-inputs.json",
            sha256=hashlib.sha256(content.encode()).hexdigest(),
            size_bytes=len(content.encode()),
            mime_type="application/json",
            source="Explicit CLI scenario inputs",
            revision=1,
            uploaded_at=revised.version.recorded_at,
            synthetic=True,
        )
        ref = EvidenceReference(
            **scope(revised),
            evidence_id=identity(revised.project_id, art.sha256, "input"),
            artifact_id=art.artifact_id,
            source_kind="hypothetical_inputs",
            source_version=1,
            locator=WholeArtifact(),
        )
        revised.artifacts.append(art)
        extra_sources[art.artifact_id] = content
        revised.evidence.append(ref)
        revised.version.artifact_revisions[art.artifact_id] = 1
        if width is not None:
            e = revised.equipment[0]
            revised.equipment[0] = type(e).model_validate(
                {
                    **e.model_dump(),
                    "width_m": width,
                    "envelope_version_id": identity(
                        revised.project_id, art.sha256, e.entity_id
                    ),
                    "evidence_ids": [ref.evidence_id],
                }
            )
        if closure is not None:
            c = revised.planned_site_changes[0]
            moved = DATE.validate_python(closure)
            shift = moved - c.effective_at
            a = next(a for a in revised.activities if a.activity_id == c.activity_id)
            a.planned = TimeInterval(
                start=a.planned.start + shift, end=a.planned.end + shift
            )
            a.evidence_ids = [*a.evidence_ids, ref.evidence_id]
            c.effective_at, c.evidence_ids = moved, [*c.evidence_ids, ref.evidence_id]
        if arrival is not None:
            revised.deliveries[-1].expected_at = DATE.validate_python(arrival)
            revised.deliveries[-1].expected_interval = None
            revised.deliveries[-1].evidence_ids = [ref.evidence_id]
    sources = {}
    for a in revised.artifacts:
        candidates = [ATLAS / "sources" / a.file_name, ATLAS / "ifc" / a.file_name]
        path = next((p for p in candidates if p.is_file()), None)
        if path is not None:
            sources[str(a.artifact_id)] = path.read_bytes().decode("utf-8")
        elif a.artifact_id in extra_sources:
            sources[str(a.artifact_id)] = extra_sources[a.artifact_id]
        else:
            raise ValueError(f"Missing registered source file for {a.file_name}")
    worlds = []
    for s in (baseline, revised):
        move = s.movements[0]
        g = s.planned_site_changes[0]
        a = next(a for a in s.activities if a.activity_id == move.activity_id)
        horizon = TimeInterval(
            start=s.effective_at
            if g.effective_at > s.effective_at
            else g.effective_at - timedelta(days=1),
            end=max(g.effective_at, arrival_for(s, move.equipment_id), s.effective_at)
            + timedelta(days=8),
        )
        frames = []
        for t in state_boundaries(s, horizon)[:-1]:
            state = geometry_at(s, t)
            frames.append(
                {
                    "effective_at": t.isoformat(),
                    "active_ids": sorted({str(e.entity_id) for e in state.elements}),
                    "elements": [e.model_dump(mode="json") for e in state.elements],
                    "motion": plan_move(motion_input(s, move, t)).model_dump(
                        mode="json"
                    ),
                }
            )
        windows = find_access_windows(
            AccessWindowInput(
                **scope(s),
                snapshot=s,
                equipment_id=move.equipment_id,
                start=move.start,
                target=move.target,
                horizon=horizon,
                duration_s=a.duration_s,
                earliest_arrival=arrival_for(s, move.equipment_id),
            )
        )
        bundle = run_analysis(s, AnalysisScope(**scope(s), effective_at=s.effective_at))
        request = recovery_request(s, config)
        recovery = evaluate_recovery(request)
        worlds.append(
            {
                "snapshot": s.model_dump(mode="json"),
                "frames": frames,
                "windows": windows.model_dump(mode="json"),
                "graph": build_graph(s).model_dump(mode="json"),
                "analysis": bundle.model_dump(mode="json"),
                "scenarios": [c.model_dump(mode="json") for c in request.scenarios],
                "recovery": recovery.model_dump(mode="json"),
            }
        )
    return {
        "schema_version": "1.0",
        "synthetic": True,
        "hypothetical_overrides": bool(extra_sources),
        "meshes": [m.model_dump(mode="json") for m in imported.meshes],
        "worlds": worlds,
        "source_text": sources,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--width-m", type=float)
    parser.add_argument("--closure", help="Timezone-aware proposed partition start")
    parser.add_argument("--arrival", help="Timezone-aware proposed arrival")
    parser.add_argument(
        "--glb",
        type=Path,
        help="Write the interoperable IFC-derived Y-up mesh artifact",
    )
    args = parser.parse_args()
    if args.width_m is not None and args.width_m <= 0:
        parser.error("--width-m must be positive")
    data = replay(width=args.width_m, closure=args.closure, arrival=args.arrival)
    if args.output is None:
        args.output = ROOT / (
            "var/atlas-scenario.json"
            if data["hypothetical_overrides"]
            else "frontend/public/atlas/workspace.json"
        )
    if args.glb:
        from passage.contracts.geometry import TriangleMesh
        from passage.intelligence.bim import glb_bytes

        args.glb.parent.mkdir(parents=True, exist_ok=True)
        args.glb.write_bytes(
            glb_bytes([TriangleMesh.model_validate(m) for m in data["meshes"]])
        )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(data, separators=(",", ":"), allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    for world in data["worlds"]:
        print(f"v{world['snapshot']['world_version']}: {world['analysis']['summary']}")
