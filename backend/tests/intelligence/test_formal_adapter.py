"""Boundary checks complement the Lean library's theorem and mutation tests."""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from passage.intelligence.verification import checker, make_request, verify
from passage.intelligence.verification.protocol import certificate_hash
from passage.intelligence.verification.translation import contradiction_path, duration, timestamp

PROJECT = UUID(int=7)
RUN = UUID(int=8)


def activity(uid, ticks=2, **bounds):
    return {
        "id": uid,
        "duration": ticks,
        "releases": [],
        "fixedStarts": [],
        "fixedFinishes": [],
        "deadlines": [],
        "windows": None,
    } | bounds


def request(**metadata):
    return make_request(
        project_id=PROJECT,
        world_version=7,
        analysis_id=RUN,
        certificate_type="schedule",
        instance={"activities": [activity("assembly", releases=[0])], "edges": []},
        certificate={"assignments": [{"id": "assembly", "start": 0, "finish": 2}]},
        **metadata,
    )


def check(r, **scope):
    return verify(
        r,
        **(
            {
                "project_id": PROJECT,
                "world_version": 7,
                "analysis_id": RUN,
                "expected_input_digest": r.input_digest,
            }
            | scope
        ),
    )


def test_digest_scope_and_integrity():
    r = request()
    assert request().model_dump() == r.model_dump()
    assert check(r, project_id=uuid4()).status == "CERTIFICATE_REJECTED"
    assert check(r, scenario_id=uuid4()).status == "CERTIFICATE_REJECTED"
    assert check(r, world_version=8).status == "STALE"
    assert check(r, expected_input_digest="0" * 64).status == "STALE"
    r.certificate["assignments"][0]["start"] = 1
    assert check(r).status == "CERTIFICATE_REJECTED"
    r = request()
    r.instance["activities"][0]["duration"] = 1
    assert check(r).status == "CERTIFICATE_REJECTED"


def test_schema_cannot_coerce_or_ignore_extra_constraints():
    r = request()
    r.certificate["assignments"][0]["start"] = False
    r.certificate_digest = certificate_hash(r.input_digest, r.certificate)
    outcome = check(r)
    assert outcome.status == "CERTIFICATE_REJECTED"
    assert outcome.detail == "Malformed v1 instance or certificate."
    assert not outcome.theorem_ids and outcome.verified_proposition is None
    r.certificate["assignments"][0].update(start=0, durationOverride=True)
    r.certificate_digest = certificate_hash(r.input_digest, r.certificate)
    assert check(r).detail == "Malformed v1 instance or certificate."


def test_explicit_abstention_and_missing_binary(monkeypatch, tmp_path):
    monkeypatch.setattr(checker, "_LOCAL", tmp_path / "absent")
    monkeypatch.setattr(checker, "_INSTALLED", tmp_path / "absent")
    assert check(request(unsupported_constraints=["Working shifts"])).status == "UNSUPPORTED"
    assert check(request(inconclusive_reason="Incomplete geometry.")).status == "INCONCLUSIVE"
    assert check(request()).status == "VERIFIER_UNAVAILABLE"


@pytest.mark.parametrize(
    "response,expected",
    [
        (
            b'{"accepted":true,"theorem":"unrelated","version":"1","toolchain":"4.19.0"}',
            "VERIFIER_UNAVAILABLE",
        ),
        (b'{"accepted":"yes","version":"1","toolchain":"4.19.0"}', "VERIFIER_UNAVAILABLE"),
        (b"{bad json", "VERIFIER_UNAVAILABLE"),
        (None, "INCONCLUSIVE"),
    ],
)
def test_failures_never_attest(monkeypatch, response, expected):
    monkeypatch.setattr(checker, "_INSTALLED", Path(__file__))
    monkeypatch.setattr(checker, "_LIMITER", Path(__file__))

    def run(_argv, **kwargs):
        if response is None:
            raise subprocess.TimeoutExpired("passage_verify", 5)
        kwargs["stdout"].write(response)
        return subprocess.CompletedProcess([], 0)

    monkeypatch.setattr(checker.subprocess, "run", run)
    outcome = check(request())
    assert outcome.status == expected
    assert outcome.verified_proposition is None and not outcome.theorem_ids


def test_exact_units_and_graph_direction():
    assert timestamp(datetime(1969, 12, 31, 23, 59, 59, 999999, tzinfo=UTC)) == -1
    assert duration(0.000001) == 1
    with pytest.raises(ValueError, match="exactly"):
        duration(0.0000001)
    instance = {
        "activities": [activity("a", releases=[7]), activity("b", fixedStarts=[8])],
        "edges": [{"source": "b", "target": "a", "kind": "REQUIRES", "lag": 0}],
    }
    assert contradiction_path(instance) == ["a", "b"]
    instance["edges"][0]["kind"] = "PRECEDES"
    assert contradiction_path(instance) == []


def test_lean_integration_when_built():
    if not (checker._LOCAL.is_file() or checker._INSTALLED.is_file()):
        pytest.skip("Build verification/ with lake build to run the executable integration.")
    r = request()
    valid = check(r)
    assert valid.status == "FORMALLY_VERIFIED", valid
    assert valid.theorem_ids == ["Passage.scheduleChecker_sound"]
    r.certificate["assignments"][0]["finish"] = 3
    r.certificate_digest = certificate_hash(r.input_digest, r.certificate)
    assert check(r).status == "CERTIFICATE_REJECTED"


def test_unrecognized_edge_attributes_and_parallel_lags():
    from benchmarks.atlas import atlas_model
    from passage.intelligence.verification.translation import normalize

    fixture, _, _ = atlas_model()
    snapshot = fixture.snapshot
    edge = next(r for r in snapshot.relationships if r.type == "PRECEDES")
    stronger = edge.model_copy(update={"relationship_id": uuid4(), "attributes": {"lag_s": 0.5}})
    snapshot.relationships.append(stronger)
    instance, _, issues = normalize(snapshot, [])
    assert not issues
    parallel = [
        e
        for e in instance["edges"]
        if e["source"] == str(edge.source_id) and e["target"] == str(edge.target_id)
    ]
    assert [e["lag"] for e in parallel] == [500000, 0]
    stronger.attributes["condition"] = "site crew confirms the lift"
    _, _, issues = normalize(snapshot, [])
    assert any("Unrecognized scheduling attributes" in issue for issue in issues)


def test_geometry_proof_cannot_cross_changed_basis():
    from benchmarks.atlas import atlas_model
    from passage.contracts.snapshot import AnalysisScope
    from passage.intelligence.pipeline import run_analysis
    from passage.intelligence.support import scope
    from passage.intelligence.verification import analysis_requests

    fixture, _, _ = atlas_model()
    s = fixture.snapshot
    bundle = run_analysis(s, AnalysisScope(**scope(s), effective_at=s.effective_at))
    assert bundle.discovery.proofs
    s.equipment[0].width_m *= 0.9
    reqs = analysis_requests(s, bundle)
    assert not any(r.certificate_type == "access" for r in reqs)
    assert all(r.unsupported_constraints for r in reqs)


def test_recovery_permission_is_checked_by_lean_at_the_intervention_date():
    from benchmarks.atlas import atlas_model
    from benchmarks.workspace import amended_snapshot, recovery_request
    from passage.intelligence.recovery import evaluate_recovery
    from passage.intelligence.verification import recovery_requests

    if not (checker._LOCAL.is_file() or checker._INSTALLED.is_file()):
        pytest.skip("Build verification/ to run recovery permission checks.")
    fixture, _, config = atlas_model()
    snapshot = amended_snapshot(fixture)
    request = recovery_request(snapshot, config)
    output = evaluate_recovery(request)
    good = recovery_requests(request, output, RUN)[0]
    meta = dict(
        project_id=good.project_id,
        world_version=good.world_version,
        analysis_id=RUN,
        scenario_id=good.scenario_id,
    )
    assert (
        verify(good, **meta, expected_input_digest=good.input_digest).status == "FORMALLY_VERIFIED"
    )
    # Keep the original candidate schedule but re-normalize against a new permission policy.
    request.permitted_windows = []
    bad = recovery_requests(request, output, RUN)[0]
    assert not bad.unsupported_constraints and not bad.inconclusive_reason
    assert (
        verify(bad, **meta, expected_input_digest=bad.input_digest).status == "CERTIFICATE_REJECTED"
    )
    assert any(e["source"].startswith("intervention/") for e in bad.instance["edges"])
    assert good.input_digest != bad.input_digest


def test_replay_binds_the_original_path_even_when_another_path_is_valid():
    instance = {
        "activities": [activity(uid) for uid in ("a", "b", "c")],
        "edges": [
            {"source": "a", "target": uid, "kind": "PRECEDES", "lag": 0}
            for uid in ("b", "c")
        ],
    }
    basis = dict(project_id=PROJECT, world_version=7, analysis_id=RUN,
                 instance=instance, certificate_type="dependency")
    original = make_request(**basis, certificate={"path": ["a", "b"]})
    other = make_request(**basis, certificate={"path": ["a", "c"]})
    assert original.input_digest == other.input_digest
    outcome = check(other, expected_certificate_digest=original.certificate_digest)
    assert outcome.status == "CERTIFICATE_REJECTED"
    assert outcome.verified_proposition is None


def test_unresolved_recovery_does_not_reconstruct_the_branch_or_drop_other_results():
    from benchmarks.atlas import atlas_model
    from benchmarks.workspace import amended_snapshot, recovery_request
    from passage.intelligence.recovery import evaluate_recovery
    from passage.intelligence.verification import recovery_requests

    fixture, _, config = atlas_model()
    inputs = recovery_request(amended_snapshot(fixture), config)
    valid, invalid = inputs.scenarios
    invalid.changes[0].parameters["start"] = "9999-12-31T23:59:59Z"
    inputs.scenarios = [invalid, valid]

    output = evaluate_recovery(inputs)
    assert [c.status for c in output.candidates] == ["UNRESOLVED", "MODEL_VERIFIED"]
    unresolved, supported = recovery_requests(inputs, output, RUN)
    assert unresolved.scenario_id == invalid.scenario_id
    assert unresolved.inconclusive_reason == " ".join(output.candidates[0].unresolved_requirements)
    assert not unresolved.certificate
    assert supported.scenario_id == valid.scenario_id
    assert supported.certificate["assignments"]


def test_exhausted_recovery_budget_does_not_restart_geometry(monkeypatch):
    from benchmarks.atlas import atlas_model
    from benchmarks.workspace import amended_snapshot, recovery_request
    from passage.intelligence import proofs
    from passage.intelligence.recovery import evaluate_recovery
    from passage.intelligence.verification import recovery_requests

    fixture, _, config = atlas_model()
    inputs = recovery_request(amended_snapshot(fixture), config)
    inputs.time_limit_s = 1e-9
    result = evaluate_recovery(inputs)
    assert all(c.status == "UNRESOLVED" for c in result.candidates)
    monkeypatch.setattr(proofs, "discover_dependencies", lambda _: pytest.fail("Repeated geometry work"))
    attempts = recovery_requests(inputs, result, RUN)
    assert len(attempts) == len(inputs.scenarios)
    assert all("budget exhausted" in r.inconclusive_reason for r in attempts)


def test_positive_cycle_witness_is_stable_across_worker_hash_seeds():
    instance = {
        "activities": [activity(uid) for uid in ("c", "a", "b")],
        "edges": [{"source": u, "target": v, "kind": "PRECEDES", "lag": 0}
                  for u, v in (("a", "b"), ("b", "c"), ("c", "a"))],
    }
    script = (
        "import json, sys\n"
        "from passage.intelligence.verification.translation import contradiction_path\n"
        "print(json.dumps(contradiction_path(json.load(sys.stdin))))\n"
    )
    for seed in ("1", "2", "3"):
        proc = subprocess.run(
            [sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[2],
            input=json.dumps(instance), capture_output=True, text=True, check=True,
            env={**os.environ, "PYTHONHASHSEED": seed},
        )
        assert json.loads(proc.stdout) == ["a", "b", "c", "a"]


def test_standalone_adapter_abstains_when_saved_dependency_decisions_need_resolution():
    from benchmarks.atlas import atlas_model
    from benchmarks.workspace import amended_snapshot, recovery_request
    from passage.contracts.snapshot import AnalysisScope
    from passage.intelligence.pipeline import run_analysis
    from passage.intelligence.recovery import evaluate_recovery
    from passage.intelligence.support import scope
    from passage.intelligence.verification import analysis_requests, recovery_requests

    fixture, _, config = atlas_model()
    snapshot = amended_snapshot(fixture)
    analysis = run_analysis(snapshot, AnalysisScope(**scope(snapshot), effective_at=snapshot.effective_at))
    review = snapshot.events[-1].model_copy(update={
        "event_id": uuid4(), "kind": "REVIEW_DECIDED", "sequence": 2, "idempotency_key": "review",
        "payload": {"target_type": "DEPENDENCY", "decision": "REJECTED",
                    "target_id": str(analysis.discovery.proofs[0].proof_id)},
    })
    snapshot.events.append(review)
    analysis = run_analysis(snapshot, AnalysisScope(**scope(snapshot), effective_at=snapshot.effective_at))
    inputs = recovery_request(snapshot, config)
    candidates = evaluate_recovery(inputs)
    attempts = [*analysis_requests(snapshot, analysis), *recovery_requests(inputs, candidates, RUN)]
    assert len(attempts) == 1 + len(inputs.scenarios)
    for attempt in attempts:
        assert "reviewed" in attempt.inconclusive_reason
        assert not attempt.certificate
        result = verify(attempt, project_id=snapshot.project_id, world_version=snapshot.world_version,
                        analysis_id=attempt.analysis_id, scenario_id=attempt.scenario_id,
                        expected_input_digest=attempt.input_digest)
        assert result.status == "INCONCLUSIVE"
