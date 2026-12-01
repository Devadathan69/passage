"""Bounded rectangular SE(2) motion with conservative sweeps and axis-cut certificates."""

import heapq
import math
from functools import lru_cache
from itertools import count
from time import monotonic

from shapely import LineString, Polygon, STRtree, union_all

from passage.contracts.geometry import MotionPlanningInput, MotionPlanningResult, Pose

from ..support import confidence, scope

TOL = 1e-7
LIMIT = 45_000
VERSION = "swept-lattice/1"
EXCLUSIONS = [
    "One planar rigid rectangle. Rigging, load capacity and operating permission require review."
]


def shortest_angle(a, b):
    return (b - a + math.pi) % math.tau - math.pi


def pose_tuple(p):
    return (p.x_m, p.y_m, p.theta_rad)


class Domain:
    def __init__(self, data):
        self.input = data
        self.floor = Polygon(data.traversable_floor, data.floor_holes)
        self.obstacles, self.ids = [], []
        margin = data.equipment.lateral_clearance_m + data.uncertainty_margin_m
        self.a = data.equipment.length_m / 2 + margin
        self.b = data.equipment.width_m / 2 + margin
        elements = [
            e
            for e in data.geometry.elements
            if (e.valid_from is None or e.valid_from <= data.effective_at)
            and (e.valid_to is None or data.effective_at < e.valid_to)
        ]
        floors = [e for e in elements if e.planning_role == "FLOOR"]
        if len(floors) != 1 or not Polygon(floors[0].footprint, floors[0].holes).equals(self.floor):
            raise ValueError(
                "The planning domain must match one floor active at the requested time."
            )
        ground = floors[0].z_max
        for e in elements:
            if e.planning_role == "UNCLASSIFIED":
                raise ValueError("Unclassified geometry prevents a complete route check.")
            if (
                e.planning_role not in {"OBSTACLE", "EQUIPMENT"}
                or e.entity_id == data.equipment.entity_id
            ):
                continue
            if e.z_max <= ground or e.z_min >= ground + data.equipment.height_m:
                continue
            self.obstacles.append(Polygon(e.footprint, e.holes))
            self.ids.append(e.entity_id)
        if any(
            not p.is_valid or p.is_empty or p.area <= TOL for p in [self.floor, *self.obstacles]
        ):
            raise ValueError("A floor or obstacle footprint is invalid.")
        self.index = STRtree(self.obstacles)

    def footprint(self, q):
        x, y, theta = q
        c, s = math.cos(theta), math.sin(theta)
        return Polygon(
            [
                (x + a * c - b * s, y + a * s + b * c)
                for a, b in [
                    (-self.a, -self.b),
                    (self.a, -self.b),
                    (self.a, self.b),
                    (-self.a, self.b),
                ]
            ]
        )

    def clear(self, shape):
        return (
            self.floor.covers(shape) and len(self.index.query(shape, predicate="intersects")) == 0
        )

    def swept(self, p, q):
        # The hull covers interpolated chords. Enlarge it by the maximum corner arc sagitta.
        delta = shortest_angle(p[2], q[2])
        n = max(1, math.ceil(abs(delta) / (math.pi / 12)))
        previous = self.footprint(p)
        radius = math.hypot(self.a, self.b)
        pad = radius * (1 - math.cos(abs(delta) / (2 * n))) / math.cos(math.pi / 32) + TOL
        for i in range(1, n + 1):
            t = i / n
            following = self.footprint(
                (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t, p[2] + delta * t)
            )
            hull = previous.union(following).convex_hull.buffer(pad, quad_segs=8)
            if not self.clear(hull):
                return False
            previous = following
        return True

    def separating_cut(self, start, goal):
        # Every crossing rectangle contains a centred disk of diameter 2*min(a,b).
        bounds = self.floor.bounds
        blocked = union_all(self.obstacles)
        for axis in (0, 1):
            for cut in sorted({(p.bounds[axis] + p.bounds[axis + 2]) / 2 for p in self.obstacles}):
                if not min(start[axis], goal[axis]) < cut < max(start[axis], goal[axis]):
                    continue
                pts = (
                    [(cut, bounds[1] - 1), (cut, bounds[3] + 1)]
                    if axis == 0
                    else [(bounds[0] - 1, cut), (bounds[2] + 1, cut)]
                )
                line = LineString(pts)
                sections = self.floor.intersection(line).difference(blocked)
                pieces = getattr(sections, "geoms", [sections])
                width = max((p.length for p in pieces), default=0.0)
                if width + TOL < 2 * min(self.a, self.b):
                    ids = sorted(
                        {
                            uid
                            for uid, p in zip(self.ids, self.obstacles, strict=True)
                            if p.intersects(line)
                        },
                        key=str,
                    )
                    return ids, (
                        f"Full floor cut at {'xy'[axis]}={cut:.4f} m. Largest connected opening "
                        f"{width:.4f} m; minimum inflated diameter {2 * min(self.a, self.b):.4f} m."
                    )
        return None


def search(domain, start, target, deadline):
    d = domain.input
    for mid in [(target[0], start[1]), (start[0], target[1])]:
        for path in [[start, target], [start, (*mid, start[2]), (*mid, target[2]), target]]:
            path = [p for i, p in enumerate(path) if i == 0 or p != path[i - 1]]
            if all(domain.swept(p, q) for p, q in zip(path, path[1:])):
                return path, "Validated continuous connector", 0
    step = d.resolution_m
    bins = max(4, math.ceil(math.tau / d.rotation_step_rad))
    if bins > 144 or step < 0.01:
        return None, "Resolution exceeds the supported lattice budget", 0
    turn = math.tau / bins
    radius = math.hypot(domain.a, domain.b)

    def pose(node):
        x, y, k = node
        return (start[0] + x * step, start[1] + y * step, start[2] + k * turn)

    def heuristic(p):
        return math.dist(p[:2], target[:2]) + abs(shortest_angle(p[2], target[2])) * radius

    @lru_cache(maxsize=60_000)
    def free(node):
        return domain.clear(domain.footprint(pose(node)))

    first = (0, 0, 0)
    costs, parents, ties = {first: 0.0}, {}, count()
    queue = [(heuristic(start), next(ties), 0.0, first)]
    expanded = 0
    while queue:
        if monotonic() >= deadline or expanded >= LIMIT:
            return None, "Time or expansion limit reached", expanded
        _, _, g, node = heapq.heappop(queue)
        if g != costs[node]:
            continue
        expanded += 1
        p = pose(node)
        if math.dist(p[:2], target[:2]) <= 2 * step and domain.swept(p, target):
            path = [target, p]
            while node in parents:
                node = parents[node]
                path.append(pose(node))
            return path[::-1], "Validated SE(2) lattice and terminal connector", expanded
        x, y, k = node
        for dx, dy, dk in [
            (1, 0, 0),
            (-1, 0, 0),
            (0, 1, 0),
            (0, -1, 0),
            (1, 1, 0),
            (-1, 1, 0),
            (1, -1, 0),
            (-1, -1, 0),
            (0, 0, 1),
            (0, 0, -1),
        ]:
            dest = (x + dx, y + dy, (k + dk) % bins)
            new = g + math.hypot(dx, dy) * step + abs(dk) * turn * radius
            if new >= costs.get(dest, math.inf) or not free(dest):
                continue
            q = pose(dest)
            if domain.swept(p, q):
                costs[dest], parents[dest] = new, node
                heapq.heappush(queue, (new + heuristic(q), next(ties), new, dest))
    return None, "Finite lattice exhausted", expanded


def plan_move(input: MotionPlanningInput) -> MotionPlanningResult:
    deadline = monotonic() + input.time_limit_s
    base = dict(
        **scope(input),
        algorithm_version=VERSION,
        resolution_m=input.resolution_m,
        equipment_id=input.equipment.entity_id,
        effective_at=input.effective_at,
        rotation_step_rad=input.rotation_step_rad,
        validation_tolerance_m=TOL,
        uncertainty_margin_m=input.uncertainty_margin_m,
        limitations=EXCLUSIONS.copy(),
    )
    evidence = {
        e.evidence_id: e
        for e in input.evidence
        if e.project_id == input.project_id and e.world_version <= input.world_version
    }
    required = set(input.equipment.evidence_ids)
    required.update(uid for e in input.geometry.elements for uid in e.evidence_ids)
    if (
        not input.geometry.coverage_complete
        or not required.issubset(evidence)
        or input.vertical_limit_m is None
    ):
        return MotionPlanningResult(
            **base,
            status="INCONCLUSIVE",
            explored_domain="A complete coverage declaration, resolved source evidence and vertical limit are required.",
        )
    base.update(
        evidence=list(evidence.values()),
        confidence=confidence(
            identities_linked=True, inputs_sourced=True, declared_model_coverage=True
        ),
    )
    try:
        domain = Domain(input)
    except ValueError as exc:
        return MotionPlanningResult(**base, status="INCONCLUSIVE", explored_domain=str(exc))
    if input.equipment.height_m > input.vertical_limit_m:
        return MotionPlanningResult(
            **base,
            status="BLOCKED_IN_MODEL",
            explored_domain="Equipment exceeds the supplied full-route height limit.",
        )
    start, target = pose_tuple(input.start), pose_tuple(input.target)
    for label, q in [("start", start), ("target", target)]:
        footprint = domain.footprint(q)
        if not domain.clear(footprint):
            ids = {domain.ids[i] for i in domain.index.query(footprint, predicate="intersects")}
            return MotionPlanningResult(
                **base,
                status="BLOCKED_IN_MODEL",
                blocking_geometry_ids=sorted(ids),
                explored_domain=f"The specified {label} pose overlaps an obstacle or extends outside the floor.",
            )
    cut = domain.separating_cut(start, target)
    if cut:
        return MotionPlanningResult(
            **base, status="BLOCKED_IN_MODEL", blocking_geometry_ids=cut[0], explored_domain=cut[1]
        )
    path, reason, expanded = search(domain, start, target, deadline)
    status = (
        "FEASIBLE_IN_MODEL"
        if path
        else ("NO_PATH_FOUND" if reason == "Finite lattice exhausted" else "INCONCLUSIVE")
    )
    return MotionPlanningResult(
        **base,
        status=status,
        poses=[Pose(x_m=x, y_m=y, theta_rad=a) for x, y, a in (path or [])],
        explored_domain=f"{reason}. Expanded {expanded} lattice configurations.",
    )
