"""Measure the labeled analytic gate family, independently of the Atlas runtime fixture."""

import argparse
import hashlib
import heapq
import json
import platform
import statistics
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from uuid import NAMESPACE_URL, uuid5

import numpy as np
import shapely
from shapely import LineString, Polygon, box

from passage.contracts.evidence import EvidenceReference, WholeArtifact
from passage.contracts.geometry import (
    EquipmentSpecification,
    GeometryManifest,
    MeshElement,
    MotionPlanningInput,
    Pose,
)
from passage.intelligence.spatial import plan_move

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "benchmarks/fixtures/gates.json"


def case(width, dims):
    source = CONFIG.read_bytes()
    project = uuid5(NAMESPACE_URL, "PASSAGE-Bench/analytic-gates")

    def uid(label):
        return uuid5(project, label)

    base = {"project_id": project, "world_version": 0}
    ref = EvidenceReference(
        **base,
        evidence_id=uid("source"),
        artifact_id=uid(hashlib.sha256(source).hexdigest()),
        source_kind="synthetic_benchmark",
        source_version=1,
        locator=WholeArtifact(),
    )

    def part(label, role, ring, z_min, z_max):
        return MeshElement(
            entity_id=uid(label),
            planning_role=role,
            footprint=list(ring.exterior.coords),
            z_min=z_min,
            z_max=z_max,
            state="BASELINE",
            evidence_ids=[ref.evidence_id],
        )

    floor = part("floor", "FLOOR", box(0, 0, 10, 6), -0.1, 0)
    lower = part("south", "OBSTACLE", box(4.9, 0, 5.1, 3 - width / 2), 0, 3)
    upper = part("north", "OBSTACLE", box(4.9, 3 + width / 2, 5.1, 6), 0, 3)
    equipment = EquipmentSpecification(
        **base,
        entity_id=uid("package"),
        envelope_version_id=uid(str(dims)),
        length_m=dims[0],
        width_m=dims[1],
        lateral_clearance_m=dims[2],
        height_m=2.1,
        evidence_ids=[ref.evidence_id],
    )
    geometry = GeometryManifest(
        **base,
        model_id=uid("gate"),
        geometry_version_id=uid(str(width)),
        local_origin=(0, 0, 0),
        coverage_complete=True,
        elements=[floor, lower, upper],
    )
    return MotionPlanningInput(
        **base,
        geometry=geometry,
        equipment=equipment,
        evidence=[ref],
        effective_at=datetime(2026, 12, 1, tzinfo=UTC),
        traversable_floor=floor.footprint,
        start=Pose(x_m=1.5, y_m=3, theta_rad=0),
        target=Pose(x_m=8.5, y_m=3, theta_rad=0),
        vertical_limit_m=2.8,
        resolution_m=0.25,
        rotation_step_rad=0.25,
        time_limit_s=2,
    )


def point_astar(data):
    floor = Polygon(data.traversable_floor)
    obstacles = [
        Polygon(e.footprint) for e in data.geometry.elements if e.planning_role == "OBSTACLE"
    ]
    start = (data.start.x_m, data.start.y_m)
    goal = (data.target.x_m, data.target.y_m)
    costs = {start: 0}
    queue = [(0, 0, start)]
    while queue:
        _, g, p = heapq.heappop(queue)
        if p == goal:
            return True
        for dx, dy in ((0.25, 0), (-0.25, 0), (0, 0.25), (0, -0.25)):
            q = (p[0] + dx, p[1] + dy)
            if g + 0.25 >= costs.get(q, float("inf")):
                continue
            seg = LineString([p, q])
            if floor.covers(seg) and not any(seg.intersects(o) for o in obstacles):
                costs[q] = g + 0.25
                h = abs(q[0] - goal[0]) + abs(q[1] - goal[1])
                heapq.heappush(queue, (g + 0.25 + h, g + 0.25, q))
    return False


def evaluate():
    spec = json.loads(CONFIG.read_bytes())
    rows = []
    for dims in spec["equipment"]:
        for width in spec["widths_m"]:
            data = case(width, dims)
            # Straight horizontal translation is sufficient when this strict gap exceeds the width;
            # every rotated rectangle contains a disk of that diameter at this separating gate.
            expected = "FEASIBLE_IN_MODEL" if width > dims[1] + 2 * dims[2] else "BLOCKED_IN_MODEL"
            start = perf_counter()
            result = plan_move(data)
            elapsed = (perf_counter() - start) * 1000
            rows.append(
                {
                    "dimensions_m": dims,
                    "opening_m": width,
                    "expected": expected,
                    "actual": result.status,
                    "point_astar_found_path": point_astar(data),
                    "planner_ms": round(elapsed, 3),
                }
            )
    abstentions = [
        plan_move(case(2.15, spec["equipment"][0]).model_copy(update=change)).status
        for change in ({"vertical_limit_m": None}, {"evidence": []})
    ]
    ms = [r["planner_ms"] for r in rows]
    return {
        "suite": "analytic-gates/1",
        "fixture_sha256": hashlib.sha256(CONFIG.read_bytes()).hexdigest(),
        "synthetic": True,
        "independently_blind": False,
        "python": platform.python_version(),
        "platform": platform.system(),
        "shapely": shapely.__version__,
        "cases": len(rows),
        "correct": sum(r["expected"] == r["actual"] for r in rows),
        "false_feasible": sum(
            r["actual"] == "FEASIBLE_IN_MODEL" and r["expected"] == "BLOCKED_IN_MODEL" for r in rows
        ),
        "point_astar_false_feasible": sum(
            r["point_astar_found_path"] and r["expected"] == "BLOCKED_IN_MODEL" for r in rows
        ),
        "missing_input_results": abstentions,
        "median_planner_ms": round(statistics.median(ms), 3),
        "p95_planner_ms": round(float(np.percentile(ms, 95)), 3),
        "results": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = evaluate()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, indent=2))
    if report["correct"] != report["cases"] or set(report["missing_input_results"]) != {
        "INCONCLUSIVE"
    }:
        raise SystemExit(1)
