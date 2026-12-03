"""Evaluate bounded, isolated candidates against the same geometry and scheduling rules."""

from collections.abc import Callable
from time import monotonic
from uuid import UUID

from passage.contracts.analysis import (
    DependencyDiscoveryInput,
    DependencyDiscoveryResult,
    ImpactAnalysisInput,
    RecoveryCandidate,
    RecoveryInput,
    RecoveryResult,
)
from passage.contracts.common import TimeInterval
from passage.contracts.snapshot import ProjectSnapshot

from ..proofs import discover_dependencies
from ..spatial import plan_move
from ..spatial.state import motion_input, state_boundaries
from ..support import scope
from ..temporal import analyze_impact, changed_snapshot
from ..temporal.scheduling import DATE


def evaluate_recovery(
    input: RecoveryInput,
    *,
    review_discovery: Callable[[UUID, ProjectSnapshot, DependencyDiscoveryResult], DependencyDiscoveryResult] | None = None,
) -> RecoveryResult:
    s = input.snapshot
    output = RecoveryResult(
        **scope(s),
        status="COMPLETE",
        objective=input.objective,
        time_limit_s=input.time_limit_s,
        limitations=[
            "Ranks supplied bounded candidates by projected finish then total absolute schedule change. "
            "Costs and resource capacity are outside this comparison."
        ],
    )
    deadline = monotonic() + (input.time_limit_s or 30)
    ranks = []
    valid_sources = {e.evidence_id for e in s.evidence}
    for scenario in input.scenarios:
        item = RecoveryCandidate(
            **scope(s),
            scenario_id=scenario.scenario_id,
            status="UNRESOLVED",
            required_approvals=["Project planner and affected supplier or site coordinator"],
        )
        output.candidates.append(item)
        try:
            if (scenario.project_id, scenario.world_version, scenario.parent_version) != (
                s.project_id,
                s.world_version,
                s.world_version,
            ):
                raise ValueError("Scenario does not match the parent project and world version.")
            if input.constraints or input.objective != ["project_finish", "schedule_disruption"]:
                raise ValueError("Unsupported objective or additional constraint requires review.")
            if monotonic() >= deadline:
                raise ValueError("Candidate evaluation budget exhausted.")
            for change in scenario.changes:
                if change.kind not in input.allowed_actions:
                    raise ValueError("Action is outside the permitted set.")
                bounds = [
                    w.window
                    for w in input.permitted_windows
                    if w.entity_id == change.entity_id
                    and w.kind == change.kind
                    and set(w.evidence_ids) <= valid_sources
                ]
                at = DATE.validate_python(
                    change.parameters.get("expected_at" if change.kind == "UPDATE_ETA" else "start")
                )
                if not any(w.start <= at <= w.end for w in bounds):
                    raise ValueError("The proposed date has no source-backed permission window.")
            branch = changed_snapshot(s, scenario.changes)
            if not branch.movements:
                raise ValueError("A mapped movement is required.")
            discovery = discover_dependencies(DependencyDiscoveryInput(**scope(s), snapshot=branch))
            if review_discovery is not None:
                discovery = review_discovery(scenario.scenario_id, branch, discovery)
            if discovery.review_reasons:
                raise ValueError(
                    "Dependency checks are unresolved: " + " ".join(discovery.review_reasons)
                )
            impact = analyze_impact(
                ImpactAnalysisInput(
                    **scope(s),
                    snapshot=branch,
                    proposed_relationships=discovery.proposed_relationships,
                )
            )
            item.impact = impact
            if impact.status == "INFEASIBLE_IN_MODEL":
                item.status = "INFEASIBLE"
                item.unresolved_requirements.extend(impact.unresolved_constraints)
                continue
            if impact.status != "FEASIBLE_IN_MODEL":
                raise ValueError("Schedule availability is unresolved.")
            schedule = {a.activity_id: a for a in impact.schedule}
            for move in branch.movements:
                a = schedule[move.activity_id]
                if not a.projected:
                    raise ValueError("Movement duration must be positive.")
                at = a.projected.start
                bounds = state_boundaries(branch, TimeInterval(start=at, end=a.projected.end))
                if len(bounds) > 2:
                    raise ValueError("A geometry change occurs during the proposed movement.")
                data = motion_input(branch, move, at)
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise ValueError("Candidate evaluation budget exhausted.")
                item.motion = plan_move(
                    data.model_copy(update={"time_limit_s": min(data.time_limit_s, remaining)})
                )
                if item.motion.status == "BLOCKED_IN_MODEL":
                    item.status = "INFEASIBLE"
                    item.unresolved_requirements.append(
                        item.motion.explored_domain or "Modeled collision."
                    )
                    break
                if item.motion.status != "FEASIBLE_IN_MODEL":
                    raise ValueError("Movement could not be verified.")
            else:
                if monotonic() >= deadline:
                    raise ValueError("Candidate evaluation budget exhausted.")
                item.status = "MODEL_VERIFIED"
                ranks.append(
                    (
                        max(a.projected_finish for a in impact.schedule),
                        sum(abs(a.finish_delta_s or 0) for a in impact.schedule),
                        str(item.scenario_id),
                        item,
                    )
                )
        except (ValueError, KeyError) as exc:
            item.unresolved_requirements.append(str(exc))
    for rank, (*_, candidate) in enumerate(sorted(ranks, key=lambda item: item[:3]), 1):
        candidate.rank = rank
    if any(c.status == "UNRESOLVED" for c in output.candidates):
        output.status = "REVIEW_REQUIRED"
    return output
