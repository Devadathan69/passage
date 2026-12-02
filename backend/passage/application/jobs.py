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
    RecoveryInput,
    RecoveryResult,
    RecoveryScenario,
)
from passage.contracts.evidence import Artifact, EvidenceReference, WholeArtifact
from passage.contracts.snapshot import AnalysisScope, ProjectSnapshot
from passage.contracts.world import ProjectEvent
from passage.persistence.platform import JobClaim, PlatformStore
from passage.providers.gemini import configured_provider

from .commands import (
    AnalysisCommand,
    CaptureProfile,
    ImportCommand,
    MatchReviewRecord,
    ScenarioRunCommand,
    UpdateEventCommand,
)
from .errors import PassageError, unavailable
from .inputs import ImportReviewRequired, apply_import, read_artifact, rebind_baseline
from .queries import save_bundle
from .workflow import Workflow, advance, check_version, invalid, safe_validation, with_event

logger = logging.getLogger("passage.worker")


@dataclass
class Prepared:
    analysis: AnalysisBundle | None = None
    snapshot: ProjectSnapshot | None = None
    event: ProjectEvent | None = None
    artifacts: list[Artifact] = field(default_factory=list)
    capture: CaptureProfile | None = None
    scenario_id: UUID | None = None
    recovery: RecoveryResult | None = None


def run_bundle(snapshot: ProjectSnapshot, command: AnalysisCommand | None = None) -> AnalysisBundle:
    from passage.intelligence.pipeline import run_analysis

    return run_analysis(snapshot, AnalysisScope(
        project_id=snapshot.project_id, world_version=snapshot.world_version,
        effective_at=(command.effective_at if command else None) or snapshot.effective_at,
        entity_ids=command.entity_ids if command else [],
    ))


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
        if current.world_version != 0:
            raise invalid("A baseline can be imported only into an empty project.", project)
        bindings = command.options.get("artifact_bindings", {})
        if not isinstance(bindings, dict):
            raise invalid("Artifact bindings must map template IDs to registered artifact IDs.", project)
        baseline = store.artifact(project, UUID(str(baseline_id)))
        registered = {
            UUID(key): store.artifact(project, UUID(str(value))) for key, value in bindings.items()
        }
    for artifact in registered.values():
        read_artifact(workflow.storage, artifact)
    if baseline.kind != "DOCUMENT" or baseline.mime_type != "application/json":
        raise invalid("The baseline input must be a JSON snapshot artifact.", project)
    template = ProjectSnapshot.model_validate_json(read_artifact(workflow.storage, baseline))
    snapshot = rebind_baseline(template, snapshot.project, registered)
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
    if "entity_bindings" in options:
        aliases = {
            alias.external_id: str(entity.entity_id)
            for entity in snapshot.entities for alias in entity.aliases
            if alias.external_system.casefold() == "ifc" and alias.resolution_status in {
                "EXACT_MATCH", "HUMAN_REVIEWED",
            }
        }
        if isinstance(options["entity_bindings"], dict):
            options["entity_bindings"] = aliases | options["entity_bindings"]
    else:
        options["entity_bindings"] = {
            alias.external_id: str(entity.entity_id)
            for entity in snapshot.entities for alias in entity.aliases
            if alias.external_system.casefold() == "ifc" and alias.resolution_status in {
                "EXACT_MATCH", "HUMAN_REVIEWED",
            }
        }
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
    for artifact in artifacts:
        if artifact.kind == "IFC":
            file_options = {name: value for name, value in options.items() if name != "sheet"}
        elif artifact.mime_type == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
            file_options = {"sheet": options["sheet"]} if "sheet" in options else {}
        else:
            file_options = {}
        try:
            result = apply_import(
                snapshot, artifact, read_artifact(workflow.storage, artifact), file_options,
                storage=workflow.storage, provider=configured_provider(workflow.settings),
            )
        except ImportReviewRequired as error:
            error.artifact_id = artifact.artifact_id
            raise
        snapshot = result.snapshot
        generated.extend(result.artifacts)
    deliveries = [item for item in snapshot.deliveries if item.event_id not in initial_arrivals]
    evidence = [item.evidence_id for item in snapshot.evidence if item.evidence_id not in initial_evidence]
    if deliveries:
        snapshot.effective_at = max(snapshot.effective_at, *(item.recorded_at for item in deliveries))
    snapshot, event = with_event(
        snapshot, kind="ETA_REVISED" if deliveries and command.expected_world_version else "IMPORT_COMPLETED",
        key="import:" + str(claim.status.job_id), evidence_ids=evidence,
        source="Registered project artifacts",
        payload={"artifact_ids": [str(item.artifact_id) for item in artifacts],
                 "delivery_ids": [str(item.event_id) for item in deliveries]},
    )
    return Prepared(
        analysis=run_bundle(snapshot), snapshot=snapshot, event=event, artifacts=generated, capture=profile,
    )


def prepare_event(snapshot: ProjectSnapshot, claim: JobClaim, command: UpdateEventCommand) -> Prepared:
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
    target, event = with_event(
        target, kind=command.change.kind, key="update:" + str(claim.status.job_id),
        evidence_ids=command.change.evidence_ids, payload=command.change.model_dump(mode="json"),
        source="Authenticated project change",
    )
    return Prepared(analysis=run_bundle(target), snapshot=target, event=event)


def prepare_job(workflow: Workflow, claim: JobClaim) -> Prepared:
    job, data = claim.status, claim.payload.copy()
    data.pop("actor", None)
    if job.operation == "IMPORT":
        return prepare_import(workflow, claim, ImportCommand.model_validate(data))
    with workflow.sessions() as session:
        store = PlatformStore(session)
        snapshot = store.snapshot(job.project_id, job.world_version)
        if job.operation == "SCENARIO":
            scenario_id = UUID(data.pop("scenario_id"))
            command = ScenarioRunCommand.model_validate(data)
            scenarios = load_scenarios(store, job.project_id, scenario_id, command)
    if job.operation == "ANALYSIS":
        data.setdefault("expected_world_version", job.world_version)
        return Prepared(analysis=run_bundle(snapshot, AnalysisCommand.model_validate(data)))
    if job.operation == "UPDATE":
        return prepare_event(snapshot, claim, UpdateEventCommand.model_validate(data))
    if job.operation == "SCENARIO":
        return Prepared(
            scenario_id=scenario_id,
            recovery=evaluate_scenarios(snapshot, scenarios, command),
        )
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
    snapshot: ProjectSnapshot, scenarios: list[RecoveryScenario], command: ScenarioRunCommand,
    *, constraints: list[str] | None = None,
) -> RecoveryResult:
    from passage.intelligence.recovery import evaluate_recovery

    actions = command.allowed_actions
    return evaluate_recovery(RecoveryInput(
        project_id=snapshot.project_id, world_version=snapshot.world_version, snapshot=snapshot,
        scenarios=scenarios, allowed_actions=actions if actions is not None else [
            "UPDATE_ETA", "RESCHEDULE_ACTIVITY",
        ],
        objective=command.objective, permitted_windows=command.permitted_windows,
        constraints=constraints or [],
    ))


def publish(workflow: Workflow, claim: JobClaim, prepared: Prepared, started: float) -> None:
    job = claim.status
    with workflow.sessions.begin() as session:
        store = PlatformStore(session)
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
        result_id = None
        if prepared.analysis:
            save_bundle(store, prepared.analysis)
            result_id = prepared.analysis.run_id
        if prepared.recovery and prepared.scenario_id:
            result_id = job.job_id
            store.put_record(job.project_id, job.world_version, "scenario_result", result_id,
                             prepared.recovery.model_dump(mode="json"))
        store.finish(job.job_id, claim.token, result_id=result_id)
        store.audit(
            job.project_id, job.operation + "_SUCCEEDED", principal=claim.payload.get("actor"),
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
            if error.provider_usage:
                store.audit(job.project_id, "MODEL_EXTRACTION", world_version=job.world_version,
                            job_id=job.job_id, details=asdict(error.provider_usage))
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
