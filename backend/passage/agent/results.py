"""Validate MCP results and keep raw project text out of model context."""

import re
from typing import Literal

from pydantic import TypeAdapter

from passage.contracts.analysis import (
    AccessWindowResult,
    AnalysisBundle,
    ImpactAnalysisResult,
    RecoveryResult,
)
from passage.contracts.common import Contract, NonEmpty
from passage.contracts.evidence import EvidenceReference
from passage.contracts.geometry import MotionPlanningResult
from passage.contracts.jobs import JobStatus
from passage.contracts.mcp import EvidenceLookup, ProjectLookupResult, RootCauseTrace
from passage.contracts.snapshot import ProjectSnapshot

CANONICAL_TAG = re.compile(r"[A-Za-z0-9_.:-]{1,80}")

ADAPTERS = {
    "get_project": TypeAdapter(ProjectLookupResult),
    "get_job_status": TypeAdapter(JobStatus),
    "get_investigation_results": TypeAdapter(AnalysisBundle | RecoveryResult),
    "query_twin_at_time": TypeAdapter(ProjectSnapshot),
    "assess_move_in": TypeAdapter(MotionPlanningResult),
    "find_access_windows": TypeAdapter(AccessWindowResult),
    "trace_root_cause": TypeAdapter(RootCauseTrace),
    "get_evidence": TypeAdapter(EvidenceLookup),
}


def fields(record: Contract, *names: str) -> dict:
    return record.model_dump(mode="json", include=set(names), exclude_none=True)


def refs(records: list[EvidenceReference]) -> list[str]:
    return [str(item.evidence_id) for item in records]


def motion(result: MotionPlanningResult) -> dict:
    return fields(
        result, "status", "equipment_id", "effective_at", "algorithm_version", "blocking_geometry_ids",
        "minimum_clearance_m", "resolution_m", "uncertainty_margin_m",
    ) | {
        "evidence_ids": refs(result.evidence),
        "confidence_score": result.confidence.score if result.confidence else None,
    }


def impact(result: ImpactAnalysisResult) -> dict:
    return fields(
        result, "status", "affected_activities", "milestone_effects", "potentially_affected_ids",
        "critical_path_ids",
    ) | {"evidence_ids": refs(result.evidence)}


def snapshot(result: ProjectSnapshot) -> dict:
    return {
        "effective_at": result.effective_at.isoformat(),
        "entities": [
            fields(item, "entity_id", "type")
            | ({"canonical_tag": item.canonical_tag} if CANONICAL_TAG.fullmatch(item.canonical_tag) else {})
            for item in result.entities
        ],
        "movements": [fields(
            item, "activity_id", "equipment_id", "floor_id", "start", "target", "evidence_ids",
        ) for item in result.movements],
        "activities": [fields(
            item, "activity_id", "duration_s", "baseline", "planned", "evidence_ids",
        ) for item in result.activities],
        "order_lines": [fields(item, "order_line_id", "equipment_id") for item in result.order_lines],
        "deliveries": [fields(
            item, "event_id", "order_line_id", "kind", "expected_at", "expected_interval", "evidence_ids",
        ) for item in result.deliveries],
        "planned_site_changes": [fields(
            item, "change_id", "activity_id", "kind", "effective_at", "geometry_entity_ids",
            "evidence_ids",
        ) for item in result.planned_site_changes],
        "observations": [fields(
            item, "observation_id", "entity_candidates", "observed_at", "review_status",
        ) | {"evidence_ids": refs(item.evidence)} for item in result.observations],
    }


def project_data(result: Contract) -> dict:
    """Only give Gemini project identifiers, canonical tags, and typed engineering data."""
    match result:
        case ProjectSnapshot():
            return snapshot(result)
        case AnalysisBundle():
            return fields(result, "status", "run_id", "proof_ids") | {
                "findings": [
                    fields(
                        item, "finding_id", "category", "determination", "severity", "affected_ids",
                        "proof_ids", "review_status", "resolution_status",
                    ) | {
                        "evidence_ids": refs(item.evidence),
                        "confidence_score": item.confidence.score,
                    }
                    for item in result.finding_records
                ],
                "schedule": impact(result.impact) if result.impact is not None else None,
                "evidence_ids": refs(result.evidence),
            }
        case RecoveryResult():
            return fields(result, "status", "solver_status") | {
                "candidates": [
                    fields(item, "scenario_id", "status", "rank", "estimated_intervention_cost",
                           "cost_currency") | {
                        "motion": motion(item.motion) if item.motion else None,
                        "impact": impact(item.impact) if item.impact else None,
                    }
                    for item in result.candidates
                ]
            }
        case RootCauseTrace():
            return fields(result, "finding_id", "event_ids") | {
                "relationships": [
                    fields(item, "relationship_id", "source_id", "target_id", "type", "evidence_ids")
                    for item in result.relationships
                ],
                "evidence_ids": refs(result.evidence),
            }
        case EvidenceLookup():
            if result.proof:
                proof = result.proof
                return fields(
                    proof, "proof_id", "relationship_id", "kind", "status",
                    "review_status", "blocking_geometry_ids",
                ) | {
                    "before": fields(proof.before, "effective_at", "outcome") if proof.before else None,
                    "after": fields(proof.after, "effective_at", "outcome") if proof.after else None,
                    "evidence_ids": refs(proof.evidence),
                    "confidence_score": proof.confidence.score,
                }
            return {"evidence_id": str(result.reference.evidence_id)} if result.reference else {}
        case MotionPlanningResult():
            return motion(result)
        case AccessWindowResult():
            return fields(result, "status", "windows", "blocking_event_ids") | {
                "evidence_ids": refs(result.evidence),
            }
        case _:
            raise ValueError("Unexpected investigation result.")


class ModeledCheck(Contract):
    source_step: int
    tool: Literal["assess_move_in", "find_access_windows", "trace_root_cause"]
    result: dict


class Limitation(Contract):
    source_step: int
    description: NonEmpty
