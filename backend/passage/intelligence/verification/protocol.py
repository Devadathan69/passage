"""Versioned replay envelope. Hashes bind scope, evidence and the mathematical instance."""

import hashlib
import json
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, JsonValue

from passage.contracts.common import Contract, WorldVersion

Kind = Literal["schedule", "infeasibility", "dependency", "access", "recovery", "reachable"]
Status = Literal[
    "FORMALLY_VERIFIED",
    "CERTIFICATE_REJECTED",
    "UNSUPPORTED",
    "INCONCLUSIVE",
    "VERIFIER_UNAVAILABLE",
    "STALE",
]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
SPEC = "passage.formal/1"
CLAIMS = {
    "schedule": "The supplied assignment satisfies every encoded activity and scheduling constraint.",
    "recovery": "The hypothetical assignment satisfies the encoded schedule, access and permitted intervention windows.",
    "infeasibility": "No assignment satisfies all constraints in this encoded scheduling instance.",
    "reachable": "The supplied path endpoints are exactly the activity nodes reachable from the origin, including the origin.",
    "dependency": "The reported path follows directed dependencies in this activity graph.",
    "access": "Every schedule satisfying the supplied activity and access bounds finishes the move by the modeled closure activity's start.",
}
THEOREMS = {kind: f"Passage.{kind}Checker_sound" for kind in CLAIMS}


class RequestBasis(Contract):
    spec_version: str = SPEC
    project_id: UUID
    world_version: WorldVersion
    analysis_id: UUID
    scenario_id: UUID | None = None
    subject_id: UUID | None = None
    source_digest: Digest | None = None
    certificate_type: Kind
    instance: dict[str, JsonValue]
    claimed_result: str
    assumptions: list[str] = Field(default_factory=list)
    evidence_ids: list[UUID] = Field(default_factory=list)
    unsupported_constraints: list[str] = Field(default_factory=list)
    inconclusive_reason: str | None = None


class VerificationRequest(RequestBasis):
    certificate: dict[str, JsonValue]
    input_digest: Digest
    certificate_digest: Digest


class VerificationResult(Contract):
    verification_id: UUID
    project_id: UUID
    world_version: WorldVersion
    analysis_id: UUID
    scenario_id: UUID | None
    subject_id: UUID | None
    certificate_type: Kind
    spec_version: str
    status: Status
    verified_proposition: str | None
    input_digest: Digest
    certificate_digest: Digest
    toolchain_version: str | None
    verifier_version: str | None
    theorem_ids: list[str]
    assumptions: list[str]
    unsupported_constraints: list[str]
    evidence_ids: list[UUID]
    execution_ms: float
    human_approval_required: Literal[True] = True
    detail: str | None = None


def canonical(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")


def digest(value: object) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def certificate_hash(input_digest: str, certificate: dict) -> str:
    return digest({"input_digest": input_digest, "certificate": certificate})


def make_request(
    *,
    certificate_type: Kind,
    instance: dict,
    certificate: dict,
    project_id: UUID,
    world_version: int,
    analysis_id: UUID,
    **metadata,
) -> VerificationRequest:
    basis = RequestBasis(
        project_id=project_id,
        world_version=world_version,
        analysis_id=analysis_id,
        certificate_type=certificate_type,
        claimed_result=CLAIMS[certificate_type],
        instance=instance,
        **metadata,
    ).model_dump(mode="json")
    input_digest = digest(basis)
    return VerificationRequest(
        **basis,
        certificate=certificate,
        input_digest=input_digest,
        certificate_digest=certificate_hash(input_digest, certificate),
    )
