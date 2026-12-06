"""Prepare expensive work outside write transactions and fence publication with the job lease."""

import logging
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from threading import Event, Thread
from time import perf_counter
from uuid import UUID, uuid5

from pydantic import ValidationError
from sqlalchemy.exc import DBAPIError, TimeoutError

from passage.contracts.analysis import (
    AnalysisBundle,
    DependencyDiscoveryInput,
    DependencyDiscoveryResult,
    DependencyProof,
    ImpactAnalysisInput,
    RecoveryInput,
    RecoveryResult,
    RecoveryScenario,
)
from passage.contracts.evidence import Artifact, EvidenceReference, WholeArtifact
from passage.contracts.geometry import ObservationProposal
from passage.contracts.snapshot import AnalysisScope, ProjectSnapshot
from passage.contracts.world import ProjectEvent
from passage.intelligence.verification import analysis_requests, recovery_requests
from passage.persistence.platform import JobClaim, PlatformStore
from passage.providers.gemini import configured_provider

from .commands import (
    AnalysisCommand,
    CaptureCommand,
    CaptureProfile,
    ImportCommand,
    MatchReviewRecord,
    PlanningContextCommand,
    ScenarioRunCommand,
    UpdateEventCommand,
)
from .datasets import OPERATION as DATASET_IMPORT
from .datasets import process_dataset
from .errors import PassageError, unavailable
from .inputs import (
    ImportReviewRequired,
    apply_import,
    read_artifact,
    rebind_baseline,
    verified_artifact_path,
)
from .queries import proof_basis, save_bundle
from .verification import Check, check_requests, save_recovery
from .workflow import Workflow, advance, check_version, invalid, safe_validation, with_event

logger = logging.getLogger("passage.worker")


@dataclass
class Prepared:
    checks: list[Check] = field(default_factory=list)
    analysis: AnalysisBundle | None = None
    snapshot: ProjectSnapshot | None = None
    event: ProjectEvent | None = None
    artifacts: list[Artifact] = field(default_factory=list)
    capture: CaptureProfile | None = None
    observation: ObservationProposal | None = None
    corrected_match: tuple[UUID, UUID] | None = None
    scenario_id: UUID | None = None
    recovery: RecoveryResult | None = None


def dependency_reviews(workflow: Workflow, snapshot: ProjectSnapshot) -> dict[UUID, str]:
    """Resolve decisions visible in this immutable project version, keyed by modeled proof basis."""
    events = [
        event for event in snapshot.events
        if event.kind == "REVIEW_DECIDED" and event.payload.get("target_type") == "DEPENDENCY"
    ]
    if not events:
        return {}
    decisions = {}
    with workflow.sessions() as session:
        store = PlatformStore(session)
        for event in events:
            target = UUID(event.payload["target_id"])
            receipt = store.maybe_record(snapshot.project_id, "proof_review", target)
            if receipt is None or receipt.world_version > snapshot.world_version:
                continue
            if basis := receipt.payload.get("basis_id"):
                key = UUID(basis)
            else:
                original = store.record(snapshot.project_id, "proof", target)
                parent = store.snapshot(snapshot.project_id, original.world_version)
                key = proof_basis(parent, DependencyProof.model_validate(original.payload))
            decisions[key] = receipt.payload["decision"]
    return decisions


def reviewed_discovery(snapshot: ProjectSnapshot, discovery: DependencyDiscoveryResult,
                       reviews: dict[UUID, str]) -> DependencyDiscoveryResult:
    if not reviews:
        return discovery
    decisions = {
        proof.proof_id: decision for proof in discovery.proofs
        if (decision := reviews.get(proof_basis(snapshot, proof))) is not None
    }
    if not decisions:
        return discovery
    rejected = {proof_id for proof_id, decision in decisions.items() if decision == "REJECTED"}
    proofs = [
        proof.model_copy(update={
            "review_status": decisions[proof.proof_id],
            "status": "REJECTED" if proof.proof_id in rejected else proof.status,
        }) if proof.proof_id in decisions else proof
        for proof in discovery.proofs
    ]
    relationships = [
        edge.model_copy(update={"review_status": "APPROVED"}) if edge.proof_id in decisions else edge
        for edge in discovery.proposed_relationships if edge.proof_id not in rejected
    ]
    return discovery.model_copy(update={"proofs": proofs, "proposed_relationships": relationships})


def run_bundle(
    workflow: Workflow, snapshot: ProjectSnapshot, command: AnalysisCommand | None = None,
) -> AnalysisBundle:
    from passage.intelligence.pipeline import run_analysis
    from passage.intelligence.proofs import discover_dependencies
    from passage.intelligence.temporal import analyze_impact

    scope = AnalysisScope(
        project_id=snapshot.project_id, world_version=snapshot.world_version,
        effective_at=(command.effective_at if command else None) or snapshot.effective_at,
        entity_ids=command.entity_ids if command else [],
    )
    bundle = run_analysis(snapshot, scope)
    reviews = dependency_reviews(workflow, snapshot)
    if not reviews:
        return bundle
    effective = snapshot.model_copy(update={"effective_at": scope.effective_at})
    full = discover_dependencies(DependencyDiscoveryInput(
        project_id=snapshot.project_id, world_version=snapshot.world_version, snapshot=effective,
    )) if scope.entity_ids else bundle.discovery
    reviewed = reviewed_discovery(effective, full, reviews)
    if reviewed is full:
        return bundle
    discovery = reviewed_discovery(effective, bundle.discovery, reviews) if scope.entity_ids else reviewed
    impact = bundle.impact
    limitations = bundle.limitations
    if any(proof.status == "REJECTED" for proof in reviewed.proofs):
        impact = analyze_impact(ImpactAnalysisInput(
            project_id=snapshot.project_id, world_version=snapshot.world_version, snapshot=effective,
            proposed_relationships=reviewed.proposed_relationships,
        ))
        # Keep the modeled physical findings. A rejected precedence rule cannot clear the route.
        note = "Rejected dependency proposals were excluded from scheduling. Modeled access findings still apply."
        previous_limits = {*bundle.impact.limitations, *bundle.impact.unresolved_constraints}
        limitations = [item for item in limitations if item not in previous_limits]
        limitations.extend([*impact.unresolved_constraints, *impact.limitations, note])
    return bundle.model_copy(update={
        "discovery": discovery,
        "impact": impact,
        "limitations": limitations,
        "summary": (
            f"{len(discovery.proposed_relationships)} proposed dependencies, {len(bundle.findings)} findings. Schedule: {impact.status}."
        ),
    })


def prepare_analysis(workflow: Workflow, snapshot: ProjectSnapshot,
                     command: AnalysisCommand | None = None) -> Prepared:
    result = run_bundle(workflow, snapshot, command)
    effective = snapshot
    if command and command.effective_at:
        effective = snapshot.model_copy(update={"effective_at": command.effective_at})
    requests = analysis_requests(
        effective, result, filtered=bool(command and command.entity_ids),
        reviewed_discovery=result.discovery,
    )
    checks = check_requests(requests, snapshot.project_id, snapshot.world_version, result.run_id)
    return Prepared(analysis=result, checks=checks)


def read_import_inputs(
    workflow: Workflow, claim: JobClaim, command: ImportCommand,
) -> tuple[ProjectSnapshot, list[Artifact]]:
    project = claim.status.project_id
    with workflow.sessions() as session:
        store = PlatformStore(session)
        current = store.get_project(project)
        check_version(project, current.world_version, command.expected_world_version)
        snapshot = advance(store.snapshot(project, current.world_version)).model_copy(deep=True)
        artifacts = [store.artifact(project, key) for key in command.artifact_ids]
        baseline_id = command.options.get("baseline_artifact_id")
        if baseline_id is None:
            return snapshot, artifacts
        correcting_empty_baseline = (
            claim.payload.get("corrects_match_id") and not snapshot.entities and not snapshot.geometry
            and all(event.kind == "REVIEW_DECIDED" and event.payload.get("target_type") == "MATCH"
                    for event in snapshot.events)
        )
        if current.world_version != 0 and not correcting_empty_baseline:
            raise invalid("A baseline can be imported only into an empty project.", project)
        bindings = command.options.get("artifact_bindings", {})
        if not isinstance(bindings, dict):
            raise invalid("Artifact bindings must map template IDs to registered artifact IDs.", project)
        baseline = store.artifact(project, UUID(str(baseline_id)))
        registered = {
            UUID(key): store.artifact(project, UUID(str(value))) for key, value in bindings.items()
        }
    for artifact in registered.values():
        verified_artifact_path(workflow.storage, artifact)
    if baseline.kind != "DOCUMENT" or baseline.mime_type != "application/json":
        raise invalid("The baseline input must be a JSON snapshot artifact.", project)
    template = ProjectSnapshot.model_validate_json(read_artifact(workflow.storage, baseline))
    parent = snapshot
    snapshot = rebind_baseline(template, parent.project, registered)
    snapshot.events = parent.events
    snapshot.version = parent.version
    snapshot.artifacts = list({item.artifact_id: item for item in [*parent.artifacts, *snapshot.artifacts]}.values())
    snapshot.evidence = [*parent.evidence, *snapshot.evidence]
    snapshot.artifacts.append(baseline)
    snapshot.evidence.append(EvidenceReference(
        project_id=project, world_version=snapshot.world_version,
        evidence_id=uuid5(baseline.artifact_id, "baseline-template"),
        artifact_id=baseline.artifact_id, source_kind="baseline_template",
        locator=WholeArtifact(), source_version=baseline.revision,
    ))
    return snapshot, artifacts


def prepare_import(workflow: Workflow, claim: JobClaim, command: ImportCommand) -> Prepared:
    snapshot, artifacts = read_import_inputs(workflow, claim, command)
    options = command.options.copy()
    options.pop("baseline_artifact_id", None)
    options.pop("artifact_bindings", None)
    profile_data = options.pop("capture_profile", None)
    profile = CaptureProfile.model_validate(profile_data) if profile_data is not None else None
    correction = None
    if match_id := claim.payload.get("corrects_match_id"):
        correction = (UUID(match_id), UUID(claim.payload["corrected_artifact_id"]))
    if profile and profile.obstacle_marker and profile.obstacle_marker.entity_id not in {
        entity.entity_id for entity in snapshot.entities
    }:
        raise invalid("The capture profile must refer to an entity in the project.", snapshot.project_id)

    initial_evidence = {item.evidence_id for item in snapshot.evidence if item.world_version < snapshot.world_version}
    initial_arrivals = {item.event_id for item in snapshot.deliveries}
    generated = []
    unknown_options = set(options) - {"storey_global_id", "entity_bindings", "declared_complete_storey", "local_origin", "sheet"}
    if unknown_options:
        raise invalid("The import contains unsupported options.", snapshot.project_id)
    if command.document_roles:
        # Keep legacy imports in caller order. Typed batches resolve upstream
        # identities before documents that refer to those identities.
        priority = {"PROCUREMENT": 1, "DATASHEET": 2, "SCHEDULE": 3, "CONNECTIVITY": 4, "ETA_UPDATE": 5}
        artifacts.sort(key=lambda item: 0 if item.kind == "IFC" else priority.get(
            command.document_roles.get(item.artifact_id), 6,
        ))
    for artifact in artifacts:
        role = command.document_roles.get(artifact.artifact_id)
        if artifact.kind == "IFC":
            file_options = {name: value for name, value in options.items() if name != "sheet"}
        elif artifact.mime_type == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
            file_options = {"sheet": options["sheet"]} if "sheet" in options else {}
        else:
            file_options = {}
        try:
            content = None if (
                artifact.kind == "IFC" or role == "EVIDENCE"
                or (artifact.kind == "SOURCE" and role is None)
            ) else read_artifact(workflow.storage, artifact)
            result = apply_import(
                snapshot, artifact, content, file_options, role=role,
                storage=workflow.storage, provider=configured_provider(workflow.settings),
            )
        except ImportReviewRequired as error:
            error.artifact_id = artifact.artifact_id
            raise
        snapshot = result.snapshot
        generated.extend(result.artifacts)
    deliveries = [item for item in snapshot.deliveries if item.event_id not in initial_arrivals]
    payload = {"artifact_ids": [str(item.artifact_id) for item in artifacts],
               "delivery_ids": [str(item.event_id) for item in deliveries]}
    if command.document_roles:
        payload["document_roles"] = {str(key): value for key, value in command.document_roles.items()}
    if correction:
        artifact = next(item for item in artifacts if item.artifact_id == correction[1])
        if artifact.artifact_id not in {item.artifact_id for item in snapshot.artifacts}:
            snapshot.artifacts.append(artifact)
        snapshot.evidence.append(EvidenceReference(
            project_id=snapshot.project_id, world_version=snapshot.world_version,
            evidence_id=uuid5(claim.status.job_id, "corrected-match-source"),
            artifact_id=artifact.artifact_id, source_kind="match_correction",
            locator=WholeArtifact(), source_version=artifact.revision,
        ))
        payload |= {"corrects_match_id": str(correction[0]), "corrected_artifact_id": str(correction[1])}
    evidence = [item.evidence_id for item in snapshot.evidence if item.evidence_id not in initial_evidence]
    if deliveries:
        snapshot.effective_at = max(snapshot.effective_at, *(item.recorded_at for item in deliveries))
    snapshot, event = with_event(
        snapshot, kind="MATCH_CORRECTED" if correction else (
            "ETA_REVISED" if deliveries and command.expected_world_version else "IMPORT_COMPLETED"
        ),
        key="import:" + str(claim.status.job_id), evidence_ids=evidence,
        source="Registered project artifacts",
        payload=payload,
    )
    prepared = prepare_analysis(workflow, snapshot)
    prepared.snapshot, prepared.event = snapshot, event
    prepared.artifacts, prepared.capture, prepared.corrected_match = generated, profile, correction
    return prepared


def prepare_event(
    workflow: Workflow, snapshot: ProjectSnapshot, claim: JobClaim, command: UpdateEventCommand,
) -> Prepared:
    from passage.intelligence.temporal import changed_snapshot

    branch = changed_snapshot(snapshot, [command.change])
    target = advance(branch)
    if command.change.kind == "UPDATE_ETA":
        previous = {event.event_id: event for event in snapshot.deliveries}
        updates = [event for event in branch.deliveries if event != previous[event.event_id]]
        target.deliveries = snapshot.deliveries + [
            event.model_copy(update={
                "event_id": uuid5(claim.status.job_id, str(event.event_id)),
                "world_version": target.world_version, "recorded_at": datetime.now(UTC),
                "kind": "ETA_REVISED",
            })
            for event in updates
        ]
    elif command.change.kind == "RESCHEDULE_ACTIVITY":
        def stamp(record):
            return record.model_copy(update={
                "world_version": target.world_version,
                "evidence_ids": list(dict.fromkeys([*record.evidence_ids, *command.change.evidence_ids])),
            })

        target.activities = [
            stamp(item) if item.activity_id == command.change.entity_id else item
            for item in target.activities
        ]
        target.planned_site_changes = [
            stamp(item) if item.activity_id == command.change.entity_id else item
            for item in target.planned_site_changes
        ]
    target, event = with_event(
        target, kind=command.change.kind, key="update:" + str(claim.status.job_id),
        evidence_ids=command.change.evidence_ids, payload=command.change.model_dump(mode="json"),
        source="Authenticated project change",
    )
    prepared = prepare_analysis(workflow, target)
    prepared.snapshot, prepared.event = target, event
    return prepared


def prepare_job(workflow: Workflow, claim: JobClaim) -> Prepared:
    job, data = claim.status, claim.payload.copy()
    data.pop("actor", None)
    if job.operation == "IMPORT":
        data.pop("corrects_match_id", None)
        data.pop("corrected_artifact_id", None)
        return prepare_import(workflow, claim, ImportCommand.model_validate(data))
    if job.operation == "CAPTURE":
        return Prepared(observation=workflow.prepare_capture(job.project_id, CaptureCommand.model_validate(data)))
    with workflow.sessions() as session:
        store = PlatformStore(session)
        snapshot = store.snapshot(job.project_id, job.world_version)
        if job.operation == "SCENARIO":
            scenario_id = UUID(data.pop("scenario_id"))
            command = ScenarioRunCommand.model_validate(data)
            scenarios = load_scenarios(store, job.project_id, scenario_id, command)
    if job.operation == "ANALYSIS":
        data.setdefault("expected_world_version", job.world_version)
        return prepare_analysis(workflow, snapshot, AnalysisCommand.model_validate(data))
    if job.operation == "PLANNING_CONTEXT":
        from .planning import apply_planning_context

        target, event = apply_planning_context(
            snapshot, PlanningContextCommand.model_validate(data), job.job_id,
        )
        prepared = prepare_analysis(workflow, target)
        prepared.snapshot, prepared.event = target, event
        return prepared
    if job.operation == "UPDATE":
        return prepare_event(workflow, snapshot, claim, UpdateEventCommand.model_validate(data))
    if job.operation == "SCENARIO":
        result, checks = evaluate_scenarios(workflow, snapshot, scenarios, command, job.job_id)
        return Prepared(scenario_id=scenario_id, recovery=result, checks=checks)
    raise invalid("This job operation is unsupported.", job.project_id)


def load_scenarios(
    store: PlatformStore, project_id: UUID, scenario_id: UUID, command: ScenarioRunCommand,
) -> list[RecoveryScenario]:
    scenarios = []
    for key in dict.fromkeys([scenario_id, *command.candidate_ids]):
        record = store.record(project_id, "scenario", key)
        check_version(project_id, record.world_version, command.expected_version)
        scenarios.append(RecoveryScenario.model_validate(record.payload))
    return scenarios


def evaluate_scenarios(
    workflow: Workflow, snapshot: ProjectSnapshot, scenarios: list[RecoveryScenario], command: ScenarioRunCommand,
    analysis_id: UUID, *, constraints: list[str] | None = None,
) -> tuple[RecoveryResult, list[Check]]:
    from passage.intelligence.recovery import evaluate_recovery

    actions = command.allowed_actions
    inputs = RecoveryInput(
        project_id=snapshot.project_id, world_version=snapshot.world_version, snapshot=snapshot,
        scenarios=scenarios, allowed_actions=actions if actions is not None else [
            "UPDATE_ETA", "RESCHEDULE_ACTIVITY",
        ],
        objective=command.objective, permitted_windows=command.permitted_windows,
        constraints=constraints or [],
    )
    reviews = dependency_reviews(workflow, snapshot)
    discoveries = {}

    def apply_review(scenario_id: UUID, branch: ProjectSnapshot,
                     discovery: DependencyDiscoveryResult) -> DependencyDiscoveryResult:
        reviewed = reviewed_discovery(branch, discovery, reviews)
        discoveries[scenario_id] = reviewed
        return reviewed

    result = evaluate_recovery(inputs, review_discovery=apply_review)
    requests = recovery_requests(inputs, result, analysis_id, discoveries=discoveries)
    return result, check_requests(requests, snapshot.project_id, snapshot.world_version, analysis_id)


def publish(workflow: Workflow, claim: JobClaim, prepared: Prepared, started: float) -> None:
    job = claim.status
    with workflow.sessions.begin() as session:
        store = PlatformStore(session)
        store.get_project(job.project_id, lock=True)
        store.assert_lease(job.job_id, claim.token)
        if prepared.snapshot is not None and prepared.event is not None:
            for artifact in prepared.artifacts:
                store.add_artifact(artifact)
            store.commit_snapshot(prepared.snapshot, prepared.event, job.world_version)
            if prepared.capture:
                store.put_record(
                    job.project_id, prepared.snapshot.world_version, "capture_profile", job.project_id,
                    prepared.capture.model_dump(mode="json"), replace=True,
                )
            if prepared.corrected_match:
                match_id, artifact_id = prepared.corrected_match
                record = store.record(job.project_id, "match", match_id)
                review = MatchReviewRecord.model_validate(record.payload).model_copy(update={
                    "corrected_artifact_id": artifact_id, "replacement_job_id": job.job_id,
                })
                store.put_record(
                    job.project_id, prepared.snapshot.world_version, "match", match_id,
                    review.model_dump(mode="json"), replace=True,
                )
        result_id = None
        waiting = False
        if prepared.observation:
            observation = workflow.persist_capture(store, prepared.observation, claim.payload.get("actor"))
            result_id = observation.observation_id
            waiting = observation.review_status == "REVIEW_REQUIRED"
        if prepared.analysis:
            save_bundle(store, prepared.analysis, prepared.checks)
            result_id = prepared.analysis.run_id
        if prepared.recovery and prepared.scenario_id:
            result_id = job.job_id
            save_recovery(store, result_id, prepared.recovery, prepared.checks)
        store.finish(job.job_id, claim.token, result_id=result_id, waiting_for_review=waiting)
        store.audit(
            job.project_id, job.operation + ("_WAITING_FOR_REVIEW" if waiting else "_SUCCEEDED"),
            principal=claim.payload.get("actor"),
            world_version=prepared.snapshot.world_version if prepared.snapshot else job.world_version,
            job_id=job.job_id, duration_ms=(perf_counter() - started) * 1000,
        )


def record_failure(workflow: Workflow, claim: JobClaim, error: PassageError, started: float) -> None:
    job = claim.status
    with workflow.sessions.begin() as session:
        store = PlatformStore(session)
        store.assert_lease(job.job_id, claim.token)
        if isinstance(error, ImportReviewRequired):
            report = MatchReviewRecord(
                artifact_id=error.artifact_id, candidate_entity_ids=error.candidate_entity_ids,
                evidence=[
                    item.model_dump(mode="json") if hasattr(item, "model_dump") else item
                    for item in (error.evidence or [])
                ],
                message=error.response.message,
                extraction_candidate=error.extraction_candidate.model_dump(mode="json")
                if error.extraction_candidate else None,
            )
            store.put_record(job.project_id, job.world_version, "match", job.job_id, report.model_dump(mode="json"))
            store.finish(job.job_id, claim.token, result_id=job.job_id, waiting_for_review=True)
            provider_status = getattr(error, "provider_status", None)
            if error.provider_usage or provider_status:
                usage = asdict(error.provider_usage) if error.provider_usage else {}
                if provider_status:
                    usage["status"] = provider_status
                store.audit(job.project_id, "MODEL_EXTRACTION", world_version=job.world_version,
                            job_id=job.job_id, details=usage)
            status = "WAITING_FOR_REVIEW"
        else:
            store.fail(job.job_id, claim.token, error.response, retryable=error.status_code >= 500)
            status = error.response.code
        store.audit(
            job.project_id, job.operation + "_INTERRUPTED", world_version=job.world_version,
            job_id=job.job_id, duration_ms=(perf_counter() - started) * 1000, details={"status": status},
        )


def _refresh_while_running(workflow: Workflow, claim: JobClaim, done: Event) -> None:
    while not done.wait(30):
        try:
            with workflow.sessions.begin() as session:
                PlatformStore(session).refresh_lease(claim.status.job_id, claim.token)
        except PassageError:
            return
        except (DBAPIError, TimeoutError) as error:
            logger.warning("job_lease_refresh_failed", extra={"fields": {"type": type(error).__name__}})


def run_one(workflow: Workflow) -> bool:
    with workflow.sessions.begin() as session:
        claim = PlatformStore(session).claim()
    if claim is None:
        return False
    done = Event()
    heartbeat = Thread(target=_refresh_while_running, args=(workflow, claim, done), daemon=True)
    heartbeat.start()
    try:
        _execute(workflow, claim)
    finally:
        done.set()
    return True


def _execute(workflow: Workflow, claim: JobClaim) -> None:
    start = perf_counter()
    try:
        if claim.status.operation == DATASET_IMPORT:
            process_dataset(workflow, claim, start)
        else:
            publish(workflow, claim, prepare_job(workflow, claim), start)
        return
    except ImportReviewRequired as exc:
        error = exc
    except PassageError as exc:
        error = exc
    except (DBAPIError, TimeoutError, OSError):
        error = unavailable()
    except ValidationError as exc:
        error = safe_validation(exc, claim.status.project_id)
    except (ValueError, KeyError):
        error = invalid("The registered input or requested change could not be applied.", claim.status.project_id)
    except Exception as exc:
        logger.error("unexpected_job_error", extra={"fields": {"type": type(exc).__name__}})
        error = PassageError(500, "INTERNAL_ERROR", "The job could not be completed.")
    try:
        record_failure(workflow, claim, error, start)
    except PassageError as expired:
        if expired.status_code != 409:
            raise
        logger.info("job_lease_lost", extra={"fields": {"job_id": str(claim.status.job_id)}})
