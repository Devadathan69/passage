"""Run the installed checker with a bounded input, CPU, address space, output and wall time."""

import json
import signal
import subprocess
from pathlib import Path
from tempfile import TemporaryFile
from time import perf_counter
from uuid import UUID, uuid5

from pydantic import ValidationError

from .protocol import (
    CLAIMS,
    SPEC,
    THEOREMS,
    Status,
    VerificationRequest,
    VerificationResult,
    canonical,
    certificate_hash,
    digest,
)
from .wire import CERTIFICATES, Instance

_INSTALLED = Path("/usr/local/bin/passage_verify")
_LOCAL = Path(__file__).resolve().parents[4] / "verification/.lake/build/bin/passage_verify"
_LIMITER = Path("/usr/bin/prlimit")
_MAX_BYTES = 1_048_576
_TIMEOUT_S = 5
_VERIFIER_VERSION = "1"
_TOOLCHAIN_VERSION = "4.19.0"


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate verifier response field.")
    return fields


def verify(
    request: VerificationRequest,
    *,
    project_id: UUID,
    world_version: int,
    analysis_id: UUID,
    expected_input_digest: str,
    expected_certificate_digest: str | None = None,
    scenario_id: UUID | None = None,
) -> VerificationResult:
    start = perf_counter()

    def result(status: Status, detail: str | None = None, *, checked=False) -> VerificationResult:
        accepted = status == "FORMALLY_VERIFIED"
        verification_id = uuid5(
            project_id,
            "/".join(
                [
                    str(analysis_id),
                    str(scenario_id or ""),
                    str(world_version),
                    request.input_digest,
                    request.certificate_digest,
                    status,
                    SPEC,
                    _VERIFIER_VERSION,
                    _TOOLCHAIN_VERSION,
                ]
            ),
        )
        return VerificationResult(
            verification_id=verification_id,
            project_id=project_id,
            world_version=world_version,
            analysis_id=analysis_id,
            scenario_id=scenario_id,
            subject_id=request.subject_id,
            certificate_type=request.certificate_type,
            spec_version=request.spec_version,
            status=status,
            verified_proposition=CLAIMS[request.certificate_type] if accepted else None,
            theorem_ids=[THEOREMS[request.certificate_type]] if accepted else [],
            assumptions=request.assumptions,
            unsupported_constraints=request.unsupported_constraints,
            evidence_ids=request.evidence_ids,
            execution_ms=(perf_counter() - start) * 1000,
            input_digest=request.input_digest,
            certificate_digest=request.certificate_digest,
            verifier_version=_VERIFIER_VERSION if checked else None,
            toolchain_version=_TOOLCHAIN_VERSION if checked else None,
            detail=detail,
        )

    if (project_id, analysis_id, scenario_id) != (
        request.project_id,
        request.analysis_id,
        request.scenario_id,
    ):
        return result("CERTIFICATE_REJECTED", "Certificate belongs to a different scope.")
    if world_version != request.world_version:
        return result("STALE", "Certificate refers to another world version.")
    basis = request.model_dump(
        mode="json", exclude={"certificate", "certificate_digest", "input_digest"}
    )
    if request.input_digest != digest(basis) or request.certificate_digest != certificate_hash(
        request.input_digest,
        request.certificate,
    ):
        return result("CERTIFICATE_REJECTED", "Certificate or instance integrity check failed.")
    if expected_input_digest != request.input_digest:
        return result("STALE", "Current normalized inputs differ from the certificate basis.")
    if expected_certificate_digest is not None and expected_certificate_digest != request.certificate_digest:
        return result("CERTIFICATE_REJECTED", "Witness differs from the recorded certificate.")
    if request.spec_version != SPEC or request.unsupported_constraints:
        return result("UNSUPPORTED", "The instance contains unsupported semantics.")
    if request.claimed_result != CLAIMS[request.certificate_type]:
        return result("CERTIFICATE_REJECTED", "Claim does not match the certificate type.")
    if request.inconclusive_reason:
        return result("INCONCLUSIVE", request.inconclusive_reason)
    wire = canonical(
        {
            "kind": request.certificate_type,
            "instance": request.instance,
            "certificate": request.certificate,
        }
    )
    if len(wire) > _MAX_BYTES:
        return result("INCONCLUSIVE", "Certificate exceeds the verifier input budget.")
    try:
        Instance.model_validate(request.instance)
        CERTIFICATES[request.certificate_type].model_validate(request.certificate)
    except ValidationError:
        return result("CERTIFICATE_REJECTED", "Malformed v1 instance or certificate.")
    binary = _INSTALLED if _INSTALLED.is_file() else _LOCAL
    if not binary.is_file() or not _LIMITER.is_file():
        return result(
            "VERIFIER_UNAVAILABLE",
            "The compiled verifier or Linux resource limiter is unavailable.",
        )
    try:
        with TemporaryFile() as output:
            completed = subprocess.run(
                [
                    str(_LIMITER),
                    "--cpu=3:4",
                    "--as=536870912:536870912",
                    "--fsize=4096:4096",
                    "--core=0:0",
                    "--",
                    str(binary),
                ],
                input=wire,
                stdout=output,
                stderr=subprocess.DEVNULL,
                timeout=_TIMEOUT_S,
                env={"LEAN_NUM_THREADS": "1"},
                check=False,
            )
            if completed.returncode == -signal.SIGXCPU:
                return result("INCONCLUSIVE", "Verifier exceeded its CPU budget.")
            if completed.returncode != 0:
                return result("VERIFIER_UNAVAILABLE", "Verifier exited without a valid decision.")
            output.seek(0)
            answer = json.loads(output.read(4097), object_pairs_hook=_unique_fields)
        if (
            not isinstance(answer, dict)
            or set(answer) != {"theorem", "accepted", "version", "toolchain"}
            or answer.get("theorem") not in ("", THEOREMS[request.certificate_type])
            or type(answer.get("accepted")) is not bool
            or answer.get("version") != _VERIFIER_VERSION
            or answer.get("toolchain") != _TOOLCHAIN_VERSION
        ):
            return result("VERIFIER_UNAVAILABLE", "Unexpected verifier version or response.")
        if answer["accepted"]:
            if answer.get("theorem") != THEOREMS[request.certificate_type]:
                return result("VERIFIER_UNAVAILABLE", "Verifier returned an unexpected theorem.")
            return result("FORMALLY_VERIFIED", checked=True)
        return result(
            "CERTIFICATE_REJECTED", "The supplied witness failed the Lean check.", checked=True
        )
    except subprocess.TimeoutExpired:
        return result("INCONCLUSIVE", "Verifier exceeded its wall-time budget.")
    except (OSError, ValueError):
        return result(
            "VERIFIER_UNAVAILABLE", "Verifier could not return a valid structured response."
        )
