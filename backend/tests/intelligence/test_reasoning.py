from datetime import timedelta
from math import pi
from uuid import uuid4

import ifcopenshell
import ifcopenshell.validate
import pytest
from shapely import Polygon, box
from shapely.affinity import rotate, translate

from benchmarks.atlas import ATLAS, atlas_model
from benchmarks.workspace import amended_snapshot, recovery_request
from passage.contracts.analysis import (
    AccessWindowInput,
    DependencyDiscoveryInput,
    ImpactAnalysisInput,
)
from passage.contracts.common import TimeInterval
from passage.contracts.geometry import Pose
from passage.contracts.snapshot import AnalysisScope
from passage.intelligence.graph import build_graph
from passage.intelligence.pipeline import run_analysis
from passage.intelligence.proofs import discover_dependencies, revalidate_proof
from passage.intelligence.recovery import evaluate_recovery
from passage.intelligence.spatial import find_access_windows, plan_move
from passage.intelligence.spatial.planner import Domain
from passage.intelligence.spatial.state import motion_input
from passage.intelligence.support import scope
from passage.intelligence.temporal import analyze_impact


@pytest.fixture(scope="module")
def atlas():
    return atlas_model()


def test_ifc_is_valid_linked_and_cut_by_an_actual_void(atlas):
    f, meshes, _ = atlas
    s = f.snapshot
    model = ifcopenshell.open(ATLAS / "ifc/atlas.ifc")
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(model, logger)
    assert not logger.statements
    assert len(model.by_type("IfcRelVoidsElement")) == 1
    equip = s.equipment[0]
    mesh = next(m for m in meshes.meshes if m.entity_id == equip.entity_id)
    spans = [
        max(p[i] for p in mesh.vertices_m) - min(p[i] for p in mesh.vertices_m) for i in range(3)
    ]
    assert spans == pytest.approx((equip.length_m, equip.width_m, equip.height_m))
    wall = next(e.entity_id for e in s.entities if e.canonical_tag == "WALL-PLANT")
    parts = [Polygon(e.footprint) for e in s.geometry.elements if e.entity_id == wall]
    assert len(parts) == 2 and sum(p.area for p in parts) == pytest.approx((5 - 1.6) * 0.2)


def test_atlas_checks_the_whole_sweep_and_all_cut_openings(atlas):
    s = atlas[0].snapshot
    m, c = s.movements[0], s.planned_site_changes[0]
    data = motion_input(s, m, s.effective_at)
    route = plan_move(data)
    assert (
        route.status == "FEASIBLE_IN_MODEL"
        and route.poses[0] == m.start
        and route.poses[-1] == m.target
    )
    # Independently sample the actual uninflated cabinet plus the specified side allowance.
    floor = Polygon(data.traversable_floor)
    obstacles = [
        Polygon(e.footprint, e.holes)
        for e in data.geometry.elements
        if e.planning_role == "OBSTACLE"
    ]
    eq = data.equipment
    rect = box(
        -eq.length_m / 2 - 0.1, -eq.width_m / 2 - 0.1, eq.length_m / 2 + 0.1, eq.width_m / 2 + 0.1
    )
    for a, b in zip(route.poses, route.poses[1:]):
        for i in range(61):
            k = i / 60
            poly = translate(
                rotate(rect, a.theta_rad * (1 - k) + b.theta_rad * k, use_radians=True),
                a.x_m * (1 - k) + b.x_m * k,
                a.y_m * (1 - k) + b.y_m * k,
            )
            assert floor.covers(poly) and not any(poly.intersects(o) for o in obstacles)
    after = plan_move(motion_input(s, m, c.effective_at))
    assert after.status == "BLOCKED_IN_MODEL" and "0.9000" in after.explored_domain
    assert set(c.geometry_entity_ids).intersection(after.blocking_geometry_ids)


def test_sweep_rejects_mid_rotation_corner_even_when_endpoints_fit(atlas):
    s = atlas[0].snapshot
    data = motion_input(s, s.movements[0], s.effective_at).model_copy(deep=True)
    data.traversable_floor = list(box(-4, -4, 4, 4).exterior.coords)
    source = next(e for e in data.geometry.elements if e.planning_role == "OBSTACLE")
    # Highest corner of the inflated rectangle occurs at an intermediate orientation.
    y = 1.24
    floor = next(e for e in data.geometry.elements if e.planning_role == "FLOOR")
    data.geometry.elements = [
        floor.model_copy(update={"footprint": data.traversable_floor}),
        source.model_copy(update={"footprint": list(box(-0.4, y, 0.4, y + 0.1).exterior.coords)}),
    ]
    domain = Domain(data)
    a, b = (0, 0, 0), (0, 0, pi / 2)
    assert domain.clear(domain.footprint(a)) and domain.clear(domain.footprint(b))
    assert not domain.swept(a, b)


def test_missing_or_unknown_inputs_abstain(atlas):
    s = atlas[0].snapshot
    data = motion_input(s, s.movements[0], s.effective_at)
    assert plan_move(data.model_copy(update={"vertical_limit_m": None})).status == "INCONCLUSIVE"
    assert plan_move(data.model_copy(update={"evidence": []})).status == "INCONCLUSIVE"
    assert plan_move(data.model_copy(update={"vertical_limit_m": 1})).status == "BLOCKED_IN_MODEL"


def test_direct_motion_requires_a_floor_valid_at_the_requested_time(atlas):
    s = atlas[0].snapshot
    data = motion_input(s, s.movements[0], s.effective_at).model_copy(deep=True)
    floor = next(e for e in data.geometry.elements if e.planning_role == "FLOOR")
    floor.valid_from = s.effective_at
    floor.valid_to = s.effective_at + timedelta(days=1)
    assert plan_move(data).status == "FEASIBLE_IN_MODEL"
    for at in (floor.valid_from - timedelta(microseconds=1), floor.valid_to):
        result = plan_move(data.model_copy(update={"effective_at": at}))
        assert result.status == "INCONCLUSIVE" and not result.poses


@pytest.mark.parametrize("relationship_type", ["PRECEDES", "REQUIRES"])
def test_missing_recorded_prerequisite_keeps_schedule_unresolved(atlas, relationship_type):
    s = atlas[0].snapshot.model_copy(deep=True)
    edge = next(r for r in s.relationships if r.type == "PRECEDES")
    missing = uuid4()
    source, target = (
        (missing, edge.target_id) if relationship_type == "PRECEDES" else (edge.target_id, missing)
    )
    dangling = edge.model_copy(
        update={
            "relationship_id": uuid4(),
            "type": relationship_type,
            "source_id": source,
            "target_id": target,
        }
    )
    s.relationships.append(dangling)
    result = analyze_impact(ImpactAnalysisInput(**scope(s), snapshot=s))
    assert result.status == "INCONCLUSIVE" and result.unresolved_constraints and not result.schedule
    dangling.review_status = "REJECTED"
    assert analyze_impact(ImpactAnalysisInput(**scope(s), snapshot=s)).status == "FEASIBLE_IN_MODEL"


def test_windows_respect_full_duration_and_exact_finish(atlas):
    s = atlas[0].snapshot
    m, c = s.movements[0], s.planned_site_changes[0]
    lo, hi = c.effective_at - timedelta(days=2), c.effective_at + timedelta(days=2)
    request = AccessWindowInput(
        **scope(s),
        snapshot=s,
        equipment_id=m.equipment_id,
        horizon=TimeInterval(start=lo, end=hi),
        duration_s=86400,
        start=m.start,
        target=m.target,
        earliest_arrival=c.effective_at - timedelta(days=1),
    )
    windows = find_access_windows(request)
    assert len(windows.windows) == 1 and windows.windows[0].latest_finish == c.effective_at
    assert windows.windows[0].earliest_start == windows.windows[0].latest_start
    assert c.change_id in windows.blocking_event_ids
    assert not find_access_windows(
        request.model_copy(update={"earliest_arrival": c.effective_at - timedelta(hours=23)})
    ).windows


def test_verified_alternative_avoids_precedence_and_invalidates_proof(atlas):
    s = atlas[0].snapshot
    m, c = s.movements[0], s.planned_site_changes[0]
    d = discover_dependencies(DependencyDiscoveryInput(**scope(s), snapshot=s))
    assert len(d.proofs) == 1 and d.proofs[0].before.poses
    assert d.proposed_relationships[0].source_id == m.activity_id
    assert d.proposed_relationships[0].target_id == c.activity_id
    assert revalidate_proof(d.proofs[0], s, m, c).status == "MODEL_VERIFIED"
    changed = s.model_copy(deep=True)
    changed.equipment[0].width_m = 0.55
    # The surviving gate is offset. Supply a destination on its axis so a full alternative route is checked.
    changed.movements[0].target = Pose(x_m=7.15, y_m=8.4, theta_rad=pi / 2)
    d2 = discover_dependencies(DependencyDiscoveryInput(**scope(changed), snapshot=changed))
    assert not d2.proofs and not d2.proposed_relationships and not d2.review_reasons
    assert revalidate_proof(d.proofs[0], changed, changed.movements[0], c).status == "STALE"


def test_revised_eta_changes_impact_and_recovery_preserves_original(atlas):
    fixture, _, config = atlas
    s = amended_snapshot(fixture)
    frozen = s.model_dump_json()
    b = run_analysis(s, AnalysisScope(**scope(s), effective_at=s.effective_at))
    assert b.impact.status == "INFEASIBLE_IN_MODEL" and not b.impact.schedule
    assert {f.category for f in b.finding_records} == {"TEMPORAL", "SPATIAL"}
    schedule_only = analyze_impact(ImpactAnalysisInput(**scope(s), snapshot=s))
    test_uid = next(e.entity_id for e in s.entities if e.canonical_tag == "TEST-UPS-SYSTEM")
    test_activity = next(a for a in schedule_only.schedule if a.activity_id == test_uid)
    assert test_activity.finish_delta_s > 0
    request = recovery_request(s, config)
    result = evaluate_recovery(request)
    assert [c.rank for c in result.candidates] == [1, 2]
    assert all(c.motion.poses and c.impact.schedule for c in result.candidates)
    invalid = evaluate_recovery(request.model_copy(update={"permitted_windows": []}))
    assert all(c.status == "UNRESOLVED" and c.rank is None for c in invalid.candidates)
    assert s.model_dump_json() == frozen


def test_graph_filters_future_and_rejected_and_detects_cycle(atlas):
    s = atlas[0].snapshot.model_copy(deep=True)
    edge = next(r for r in s.relationships if r.type == "PRECEDES")
    back = edge.model_copy(
        update={
            "relationship_id": uuid4(),
            "source_id": edge.target_id,
            "target_id": edge.source_id,
        }
    )
    s.relationships.append(back)
    assert (
        analyze_impact(ImpactAnalysisInput(**scope(s), snapshot=s)).status == "INFEASIBLE_IN_MODEL"
    )
    back.review_status = "REJECTED"
    assert back.relationship_id not in {r.relationship_id for r in build_graph(s).relationships}
    assert analyze_impact(ImpactAnalysisInput(**scope(s), snapshot=s)).status == "FEASIBLE_IN_MODEL"
