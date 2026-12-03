"""Run Atlas and finite pump-house scheduling cases against the compiled Lean verifier."""

import argparse
import json
import random
from collections import Counter
from copy import deepcopy
from itertools import product
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import NAMESPACE_URL, uuid5

from passage.contracts.snapshot import AnalysisScope
from passage.intelligence.pipeline import run_analysis
from passage.intelligence.recovery import evaluate_recovery
from passage.intelligence.support import scope
from passage.intelligence.verification import (
    analysis_requests,
    make_request,
    recovery_requests,
    verify,
)

from .atlas import atlas_model
from .workspace import amended_snapshot, recovery_request

VERIFIED = "FORMALLY_VERIFIED"
REJECTED = "CERTIFICATE_REJECTED"
PUMP = uuid5(NAMESPACE_URL, "passage/benchmark/pump-house")
RUN = uuid5(PUMP, "installation")
BRANCH = uuid5(PUMP, "temporary-access")


def activity(uid, duration, **bounds):
    return {
        "id": uid,
        "duration": duration,
        "releases": [],
        "deadlines": [],
        "fixedStarts": [],
        "fixedFinishes": [],
        "windows": None,
        **bounds,
    }


def edge(source, target, kind="PRECEDES", lag=0):
    return dict(source=source, target=target, kind=kind, lag=lag)


def assignment(uid, start, finish):
    return dict(id=uid, start=start, finish=finish)


def pump_cases():
    # Separately authored fixture. The test oracle uses hand-calculated integer microseconds.
    install = activity("install", 4, releases=[6], windows=[{"start": 4, "finish": 10}])
    prep = activity("uncrate", 3, fixedStarts=[2])
    seal = activity("seal", 0, fixedStarts=[10], deadlines=[10])
    inst = {
        "activities": [prep, install, seal],
        "edges": [edge("install", "uncrate", "REQUIRES", 1), edge("install", "seal")],
    }
    slots = [
        assignment("uncrate", 2, 5),
        assignment("install", 6, 10),
        assignment("seal", 10, 10),
    ]

    def case(name, kind, witness, expected, *, instance=inst):
        req = make_request(
            certificate_type=kind,
            project_id=PUMP,
            world_version=3,
            analysis_id=RUN,
            scenario_id=BRANCH if kind == "recovery" else None,
            instance=instance,
            certificate=witness,
        )
        return name, req, expected

    yield case("pump.schedule", "schedule", {"assignments": slots}, VERIFIED)
    yield case(
        "pump.duration",
        "schedule",
        {"assignments": [slots[0], assignment("install", 6, 9), slots[2]]},
        REJECTED,
    )
    yield case("pump.missing", "schedule", {"assignments": slots[:2]}, REJECTED)
    yield case(
        "pump.duplicate", "schedule", {"assignments": slots + slots[:1]}, REJECTED
    )
    duplicate = {**inst, "activities": [*inst["activities"], install]}
    yield case(
        "pump.duplicate-definition",
        "schedule",
        {"assignments": slots},
        REJECTED,
        instance=duplicate,
    )
    yield case(
        "pump.path", "dependency", {"path": ["uncrate", "install", "seal"]}, VERIFIED
    )
    yield case(
        "pump.reversed", "dependency", {"path": ["install", "uncrate"]}, REJECTED
    )
    yield case(
        "pump.fabricated-edge", "dependency", {"path": ["uncrate", "seal"]}, REJECTED
    )
    yield case(
        "pump.access", "access", {"movement": "install", "closure": "seal"}, VERIFIED
    )
    reopening = deepcopy(inst)
    reopening["activities"][1]["windows"].append({"start": 11, "finish": 17})
    yield case(
        "pump.reopening",
        "access",
        {"movement": "install", "closure": "seal"},
        REJECTED,
        instance=reopening,
    )
    late = {**inst, "activities": [prep, {**install, "releases": [7]}, seal]}
    yield case(
        "pump.arrival-after-window",
        "infeasibility",
        {"path": ["install"]},
        VERIFIED,
        instance=late,
    )
    fixed = {**inst, "activities": [{**prep, "fixedStarts": [2, 4]}, install, seal]}
    yield case(
        "pump.conflicting-fixes",
        "infeasibility",
        {"path": ["uncrate"]},
        VERIFIED,
        instance=fixed,
    )
    cycle = {**inst, "edges": [*inst["edges"], edge("seal", "uncrate")]}
    yield case(
        "pump.positive-cycle",
        "infeasibility",
        {"path": ["uncrate", "install", "seal", "uncrate"]},
        VERIFIED,
        instance=cycle,
    )
    yield case(
        "pump.false-contradiction",
        "infeasibility",
        {"path": ["uncrate", "install", "seal"]},
        REJECTED,
    )


def differential_cases(seed=74213, count=36):
    """Exhaust the small finite domain independently, without the PASSAGE scheduler."""
    rng = random.Random(seed)
    for trial in range(count):
        left, right, lag = (rng.randrange(4) for _ in range(3))
        deadline = rng.randrange(1, 11)
        release = rng.randrange(4)
        feasible = any(
            release <= a and a + left + lag <= b and b + right <= deadline
            for a, b in product(range(11), repeat=2)
        )
        req = make_request(
            certificate_type="infeasibility",
            project_id=PUMP,
            world_version=3,
            analysis_id=RUN,
            instance={
                "activities": [
                    activity("a", left, releases=[release]),
                    activity("b", right, deadlines=[deadline]),
                ],
                "edges": [edge("a", "b", lag=lag)],
            },
            certificate={"path": ["a", "b"]},
        )
        yield f"exhaustive-{trial:02}", req, REJECTED if feasible else VERIFIED


def measure(name, req, expected, export=None):
    start = perf_counter()
    result = verify(
        req,
        project_id=req.project_id,
        world_version=req.world_version,
        analysis_id=req.analysis_id,
        scenario_id=req.scenario_id,
        expected_input_digest=req.input_digest,
    )
    elapsed = 1000 * (perf_counter() - start)
    if result.status != expected:
        raise ValueError(
            f"{name}: expected {expected}, got {result.status}. {result.detail}"
        )
    if export:
        export.mkdir(parents=True, exist_ok=True)
        (export / f"{name}.json").write_text(req.model_dump_json(indent=2) + "\n", encoding="utf-8")
        (export / f"{name}.result.json").write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return {
        "case": name,
        "type": req.certificate_type,
        "expected": expected,
        "status": result.status,
        "certificate_bytes": len(req.model_dump_json().encode()),
        "latency_ms": round(elapsed, 3),
    }


def run(export=None):
    rows = [measure(*case) for case in (*pump_cases(), *differential_cases())]
    fixture, _, config = atlas_model()
    timings = []
    for snapshot in (fixture.snapshot, amended_snapshot(fixture)):
        start = perf_counter()
        bundle = run_analysis(
            snapshot,
            AnalysisScope(**scope(snapshot), effective_at=snapshot.effective_at),
        )
        inputs = recovery_request(snapshot, config)
        recovery = evaluate_recovery(inputs)
        computed = perf_counter()
        claims = analysis_requests(snapshot, bundle)
        plans = recovery_requests(inputs, recovery, bundle.run_id)
        candidates = {c.scenario_id: c for c in recovery.candidates}
        supported = [
            r
            for r in plans
            if r.certificate_type == "recovery"
            and candidates[r.scenario_id].status == "MODEL_VERIFIED"
        ]
        if not supported:
            raise ValueError("Atlas did not produce a supported recovery plan")
        required = (
            "schedule"
            if bundle.impact.status == "FEASIBLE_IN_MODEL"
            else "infeasibility"
        )
        kinds = {r.certificate_type for r in claims}
        if kinds != {required, "access", "dependency", "reachable"} or len(supported) != 2:
            raise ValueError(f"Atlas verification coverage changed: {kinds}, {len(supported)} recovery schedules")
        for n, req in enumerate([*claims, *plans]):
            rows.append(
                measure(
                    f"Atlas.v{snapshot.world_version}.{req.certificate_type}.{n}",
                    req,
                    VERIFIED,
                    export if req is supported[0] else None,
                )
            )
        checked = perf_counter()
        # Re-seal a damaged assignment. This reaches Lean and fails the mathematical check.
        valid = supported[0]
        witness = deepcopy(valid.certificate)
        witness["assignments"][0]["finish"] += 1
        metadata = valid.model_dump(
            exclude={
                "certificate",
                "claimed_result",
                "input_digest",
                "certificate_digest",
                "spec_version",
            }
        )
        corrupt = make_request(**metadata, certificate=witness)
        rows.append(
            measure(
                f"Atlas.v{snapshot.world_version}.damaged-recovery", corrupt, REJECTED, export
            )
        )
        timings.append(
            {
                "world_version": snapshot.world_version,
                "verified_claims": len(claims) + len(plans),
                "expected_claims": 6,
                "python_reasoning_ms": round((computed - start) * 1000, 3),
                "normalization_and_checks_ms": round((checked - computed) * 1000, 3),
                "total_ms": round((checked - start) * 1000, 3),
            }
        )
    return {
        "seed": 74213,
        "cases": len(rows),
        "matched": len(rows),
        "by_status": dict(Counter(r["status"] for r in rows)),
        "certificate_types_exercised": sorted({r["type"] for r in rows}),
        "median_adapter_latency_ms": median(r["latency_ms"] for r in rows),
        "max_certificate_bytes": max(r["certificate_bytes"] for r in rows),
        "atlas_overhead": timings,
        "results": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--demo", type=Path, help="Write valid and damaged Atlas recovery envelopes with their independent Lean results.")
    args = parser.parse_args()
    report = run(args.demo)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, indent=2))
