"""Evaluate unchanged geometry intervals with full move duration and arrival constraints."""

from datetime import timedelta

from passage.contracts.analysis import AccessWindowInput, AccessWindowResult, FeasibleWindow
from passage.contracts.common import TimeInterval

from ..support import scope
from .planner import plan_move
from .state import motion_input, state_boundaries


def find_access_windows(input: AccessWindowInput) -> AccessWindowResult:
    s = input.snapshot
    matches = [m for m in s.movements if m.equipment_id == input.equipment_id]
    output = AccessWindowResult(**scope(input), status="COMPLETE")
    if len(matches) != 1:
        return output.model_copy(
            update={
                "status": "INCONCLUSIVE",
                "limitations": ["Supply one unambiguous movement definition for this equipment."],
            }
        )
    bounds = state_boundaries(s, input.horizon)
    evidence = {}
    for lo, hi in zip(bounds, bounds[1:]):
        earliest = max(t for t in [lo, input.earliest_arrival, input.prerequisites_ready_at] if t)
        latest = hi - timedelta(seconds=input.duration_s)
        if earliest > latest:
            continue
        try:
            motion = plan_move(
                motion_input(s, matches[0], lo, start=input.start, target=input.target)
            )
        except ValueError as exc:
            output.status = "INCONCLUSIVE"
            output.limitations.append(str(exc))
            continue
        evidence.update((e.evidence_id, e) for e in motion.evidence)
        if motion.status == "FEASIBLE_IN_MODEL":
            output.windows.append(
                FeasibleWindow(
                    interval=TimeInterval(start=lo, end=hi),
                    earliest_start=earliest,
                    latest_start=latest,
                    latest_finish=hi,
                )
            )
        elif motion.status == "BLOCKED_IN_MODEL":
            output.blocking_event_ids.extend(
                c.change_id
                for c in s.planned_site_changes
                if c.effective_at <= lo
                and set(c.geometry_entity_ids) & set(motion.blocking_geometry_ids)
            )
        else:
            output.status = "INCONCLUSIVE"
            output.limitations.append(motion.explored_domain or motion.status)
    output.evidence = list(evidence.values())
    output.blocking_event_ids = list(dict.fromkeys(output.blocking_event_ids))
    output.limitations.append("The entire movement must fit one unchanged geometry interval.")
    return output
