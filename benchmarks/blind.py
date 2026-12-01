"""Run unmatched case inputs and score the resulting file against a separately retained answer key."""

import argparse
import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from passage.contracts.analysis import (
    AccessWindowInput,
    DependencyDiscoveryInput,
    ImpactAnalysisInput,
    RecoveryInput,
)
from passage.contracts.geometry import MotionPlanningInput
from passage.intelligence.proofs import discover_dependencies
from passage.intelligence.recovery import evaluate_recovery
from passage.intelligence.spatial import find_access_windows, plan_move
from passage.intelligence.temporal import analyze_impact

Kind = Literal["move", "windows", "dependencies", "impact", "recovery"]


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str = Field(min_length=1)
    kind: Kind
    input: dict


def prediction(case):
    if case.kind == "move":
        result = plan_move(MotionPlanningInput.model_validate(case.input))
        return {
            "status": result.status,
            "blocking_ids": sorted(str(i) for i in result.blocking_geometry_ids),
        }
    if case.kind == "windows":
        result = find_access_windows(AccessWindowInput.model_validate(case.input))
        return {
            "status": result.status,
            "windows": [
                w.model_dump(
                    mode="json",
                    include={"earliest_start", "latest_start", "latest_finish"},
                )
                for w in result.windows
            ],
        }
    if case.kind == "dependencies":
        result = discover_dependencies(
            DependencyDiscoveryInput.model_validate(case.input)
        )
        return {
            "status": result.status,
            "edges": sorted(
                [str(r.source_id), str(r.target_id)]
                for r in result.proposed_relationships
            ),
        }
    if case.kind == "impact":
        result = analyze_impact(ImpactAnalysisInput.model_validate(case.input))
        return {
            "status": result.status,
            "finishes": {
                str(a.activity_id): a.model_dump(mode="json")["projected_finish"]
                for a in result.schedule
            },
        }
    result = evaluate_recovery(RecoveryInput.model_validate(case.input))
    return {
        "status": result.status,
        "candidates": {
            str(c.scenario_id): {"status": c.status, "rank": c.rank}
            for c in result.candidates
        },
    }


def predict(source):
    raw = source.read_bytes()
    cases = json.loads(raw)
    if not isinstance(cases, list) or not cases:
        raise ValueError("Supply a nonempty list of unlabeled cases.")
    results = {}
    for record in cases:
        c = Case.model_validate(record)
        if c.case_id in results:
            raise ValueError("Duplicate case ID.")
        results[c.case_id] = prediction(c)
    return {
        "suite": "blind/1",
        "input_sha256": hashlib.sha256(raw).hexdigest(),
        "predictions": results,
    }


def score(run, key):
    if run["input_sha256"] != key["input_sha256"]:
        raise ValueError("The answer key belongs to a different input file.")
    predictions, expected = run["predictions"], key["expected"]
    if not predictions or set(predictions) != set(expected):
        raise ValueError(
            "Every prediction requires exactly one answer with the same case ID."
        )
    matches = {}
    for uid, fields in expected.items():
        if (
            not isinstance(fields, dict)
            or not fields
            or not fields.keys() <= predictions[uid].keys()
        ):
            raise ValueError(f"Empty or unknown answer fields in {uid}")
        matches[uid] = all(predictions[uid][k] == v for k, v in fields.items())
    return {
        "cases": len(matches),
        "matched": sum(matches.values()),
        "per_case": matches,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("predict")
    p.add_argument("inputs", type=Path)
    p.add_argument("output", type=Path)
    s = sub.add_parser("score")
    s.add_argument("predictions", type=Path)
    s.add_argument("answer_key", type=Path)
    args = parser.parse_args()
    if args.command == "predict":
        result = predict(args.inputs)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
    else:
        report = score(
            json.loads(args.predictions.read_bytes()),
            json.loads(args.answer_key.read_bytes()),
        )
        print(json.dumps(report, indent=2))
        raise SystemExit(int(report["matched"] != report["cases"]))
