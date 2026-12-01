"""Compare recorded-only CPM against the same schedule with discovered constraints."""

import argparse
import json
from pathlib import Path

from passage.contracts.analysis import DependencyDiscoveryInput, ImpactAnalysisInput
from passage.intelligence.proofs import discover_dependencies
from passage.intelligence.support import scope
from passage.intelligence.temporal import analyze_impact

from .atlas import atlas_model
from .workspace import amended_snapshot


def compare():
    fixture, _, _ = atlas_model()
    cases = []
    for snapshot in (fixture.snapshot, amended_snapshot(fixture)):
        base = dict(**scope(snapshot), snapshot=snapshot)
        discovery = discover_dependencies(DependencyDiscoveryInput(**base))
        outcomes = {}
        for name, proposals in (
            ("schedule_only", []),
            ("geometry_conditioned", discovery.proposed_relationships),
        ):
            impact = analyze_impact(
                ImpactAnalysisInput(**base, proposed_relationships=proposals)
            )
            finish = max(
                (a.projected_finish for a in impact.schedule if a.projected_finish),
                default=None,
            )
            outcomes[name] = {
                "status": impact.status,
                "proposed_edges": len(proposals),
                "finish_utc": finish.isoformat() if finish else None,
                "milestones": {
                    str(x.activity_id): x.projected_finish.isoformat()
                    for x in impact.milestone_effects
                    if x.projected_finish
                },
                "unresolved": impact.unresolved_constraints,
            }
        cases.append({"world_version": snapshot.world_version, **outcomes})
    return {
        "suite": "atlas-schedule/1",
        "synthetic": True,
        "independently_blind": False,
        "calendar": "CONTINUOUS_DAY",
        "cases": cases,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    raw = json.dumps(compare(), indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(raw + "\n", encoding="utf-8", newline="\n")
    print(raw)
