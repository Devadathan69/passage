"""Shared evidence resolution and reproducible identities for pure computations."""

import hashlib
import json
from collections.abc import Iterable
from uuid import UUID, uuid5

from pydantic_core import to_jsonable_python

from passage.contracts.common import Confidence, ProjectScoped
from passage.contracts.evidence import EvidenceReference


def scope(record: ProjectScoped) -> dict:
    return {"project_id": record.project_id, "world_version": record.world_version}


def identity(project: UUID, *parts: object) -> UUID:
    payload = json.dumps(to_jsonable_python(parts), sort_keys=True, separators=(",", ":"))
    return uuid5(project, hashlib.sha256(payload.encode()).hexdigest())


def resolve(records: Iterable[EvidenceReference], ids: Iterable[UUID]) -> list[EvidenceReference]:
    wanted = set(ids)
    return sorted(
        {e.evidence_id: e for e in records if e.evidence_id in wanted}.values(),
        key=lambda e: str(e.evidence_id),
    )


def confidence(**checks: bool) -> Confidence:
    components = {key: float(value) for key, value in checks.items()}
    return Confidence(
        score=min(components.values()),
        components=components,
        basis=[
            f"{key.replace('_', ' ')}: {'present' if value else 'missing'}"
            for key, value in checks.items()
        ],
    )
