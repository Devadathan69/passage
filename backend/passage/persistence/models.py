"""Project metadata, world history, background jobs and review records."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class ProjectRow(Base):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint("current_version >= 0", name="ck_projects_world_version"),
        CheckConstraint("model_unit = 'm'", name="ck_projects_model_unit"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    timezone: Mapped[str] = mapped_column(String(100))
    current_version: Mapped[int] = mapped_column(Integer)
    model_unit: Mapped[str] = mapped_column(String(1))
    origin: Mapped[list[float]] = mapped_column(JSONB)
    synthetic: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class ProjectMemberRow(Base):
    __tablename__ = "project_members"
    __table_args__ = (
        CheckConstraint("role IN ('viewer', 'editor', 'owner')", name="ck_project_members_role"),
        Index("ix_project_members_principal", "principal"),
    )

    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    principal: Mapped[str] = mapped_column(String(128), primary_key=True)
    role: Mapped[str] = mapped_column(String(6))


class WorldSnapshotRow(Base):
    __tablename__ = "world_snapshots"
    __table_args__ = (CheckConstraint("world_version >= 0", name="ck_world_snapshots_version"),)

    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    world_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    payload: Mapped[dict] = mapped_column(JSONB)


class ProjectEventRow(Base):
    __tablename__ = "project_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "world_version"],
            ["world_snapshots.project_id", "world_snapshots.world_version"],
        ),
        UniqueConstraint("project_id", "idempotency_key", name="uq_project_events_key"),
        UniqueConstraint("project_id", "world_version", name="uq_project_events_version"),
    )

    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    world_version: Mapped[int] = mapped_column(Integer)
    idempotency_key: Mapped[str] = mapped_column(String(256))
    payload: Mapped[dict] = mapped_column(JSONB)


class ArtifactRow(Base):
    __tablename__ = "artifacts"

    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    artifact_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    payload: Mapped[dict] = mapped_column(JSONB)


class JobRow(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "world_version"],
            ["world_snapshots.project_id", "world_snapshots.world_version"],
        ),
        UniqueConstraint("project_id", "idempotency_key", name="uq_jobs_key"),
        CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'WAITING_FOR_REVIEW', 'SUCCEEDED',"
            " 'FAILED_RETRYABLE', 'FAILED_FINAL')",
            name="ck_jobs_status",
        ),
        CheckConstraint("attempt_count >= 0", name="ck_jobs_attempt_count"),
        CheckConstraint("progress >= 0 AND progress <= 1", name="ck_jobs_progress"),
        CheckConstraint(
            "(status = 'RUNNING' AND lease_token IS NOT NULL AND lease_until IS NOT NULL)"
            " OR (status <> 'RUNNING' AND lease_token IS NULL AND lease_until IS NULL)",
            name="ck_jobs_lease",
        ),
        Index("ix_jobs_ready", "status", "available_at", "created_at"),
        Index("ix_jobs_lease", "status", "lease_until"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True))
    world_version: Mapped[int] = mapped_column(Integer)
    operation: Mapped[str] = mapped_column(String(80))
    payload: Mapped[dict] = mapped_column(JSONB)
    idempotency_key: Mapped[str] = mapped_column(String(256))
    status: Mapped[str] = mapped_column(String(24))
    attempt_count: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lease_token: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    progress: Mapped[float | None] = mapped_column(Float)
    result_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    error: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))


class PlatformRecordRow(Base):
    __tablename__ = "platform_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "world_version"],
            ["world_snapshots.project_id", "world_snapshots.world_version"],
        ),
        Index("ix_platform_records_version", "project_id", "kind", "world_version"),
    )

    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    kind: Mapped[str] = mapped_column(String(40), primary_key=True)
    record_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    world_version: Mapped[int] = mapped_column(Integer)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict] = mapped_column(JSONB)


class AuditRow(Base):
    __tablename__ = "audit_actions"
    __table_args__ = (Index("ix_audit_actions_project_time", "project_id", "recorded_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    action: Mapped[str] = mapped_column(String(80))
    principal: Mapped[str | None] = mapped_column(String(128))
    world_version: Mapped[int | None] = mapped_column(Integer)
    job_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[float | None] = mapped_column(Float)
    details: Mapped[dict] = mapped_column(JSONB)
