"""Add durable membership, version history, artifact metadata and job state."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from passage.settings import Settings

revision = "0002_platform"
down_revision = "0001_projects"
branch_labels = None
depends_on = None


def upgrade() -> None:
    members = op.create_table(
        "project_members",
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("principal", sa.String(128), nullable=False),
        sa.Column("role", sa.String(6), nullable=False),
        sa.CheckConstraint("role IN ('viewer', 'editor', 'owner')", name="ck_project_members_role"),
        sa.PrimaryKeyConstraint("project_id", "principal"),
    )
    settings = Settings()
    owner = settings.legacy_project_owner or ("legacy" if settings.app_secret.get_secret_value() else "")
    if owner:
        projects = sa.table("projects", sa.column("id", sa.Uuid()))
        op.execute(
            members.insert().from_select(
                ["project_id", "principal", "role"],
                sa.select(projects.c.id, sa.literal(owner), sa.literal("owner")),
            )
        )
    op.create_index("ix_project_members_principal", "project_members", ["principal"])
    op.create_table(
        "world_snapshots",
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("world_version", sa.Integer(), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.CheckConstraint("world_version >= 0", name="ck_world_snapshots_version"),
        sa.PrimaryKeyConstraint("project_id", "world_version"),
    )
    op.create_table(
        "project_events",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("world_version", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(256), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id", "world_version"],
            ["world_snapshots.project_id", "world_snapshots.world_version"],
        ),
        sa.PrimaryKeyConstraint("project_id", "event_id"),
        sa.UniqueConstraint("project_id", "idempotency_key", name="uq_project_events_key"),
        sa.UniqueConstraint("project_id", "world_version", name="uq_project_events_version"),
    )
    op.create_table(
        "artifacts",
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("artifact_id", sa.Uuid(), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("project_id", "artifact_id"),
    )
    op.create_table(
        "jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("world_version", sa.Integer(), nullable=False),
        sa.Column("operation", sa.String(80), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("idempotency_key", sa.String(256), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_token", sa.Uuid()),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("progress", sa.Float()),
        sa.Column("result_id", sa.Uuid()),
        sa.Column("error", postgresql.JSONB(none_as_null=True)),
        sa.ForeignKeyConstraint(
            ["project_id", "world_version"],
            ["world_snapshots.project_id", "world_snapshots.world_version"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "idempotency_key", name="uq_jobs_key"),
        sa.CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'WAITING_FOR_REVIEW', 'SUCCEEDED',"
            " 'FAILED_RETRYABLE', 'FAILED_FINAL')",
            name="ck_jobs_status",
        ),
        sa.CheckConstraint("attempt_count >= 0", name="ck_jobs_attempt_count"),
        sa.CheckConstraint("progress >= 0 AND progress <= 1", name="ck_jobs_progress"),
        sa.CheckConstraint(
            "(status = 'RUNNING' AND lease_token IS NOT NULL AND lease_until IS NOT NULL)"
            " OR (status <> 'RUNNING' AND lease_token IS NULL AND lease_until IS NULL)",
            name="ck_jobs_lease",
        ),
    )
    op.create_index("ix_jobs_ready", "jobs", ["status", "available_at", "created_at"])
    op.create_index("ix_jobs_lease", "jobs", ["status", "lease_until"])
    op.create_table(
        "platform_records",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("record_id", sa.Uuid(), nullable=False),
        sa.Column("world_version", sa.Integer(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id", "world_version"],
            ["world_snapshots.project_id", "world_snapshots.world_version"],
        ),
        sa.PrimaryKeyConstraint("project_id", "kind", "record_id"),
    )
    op.create_index(
        "ix_platform_records_version", "platform_records", ["project_id", "kind", "world_version"]
    )
    op.create_table(
        "audit_actions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("principal", sa.String(128)),
        sa.Column("world_version", sa.Integer()),
        sa.Column("job_id", sa.Uuid()),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_ms", sa.Float()),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_actions_project_time", "audit_actions", ["project_id", "recorded_at"])


def downgrade() -> None:
    op.drop_table("audit_actions")
    op.drop_table("platform_records")
    op.drop_table("jobs")
    op.drop_table("artifacts")
    op.drop_table("project_events")
    op.drop_table("world_snapshots")
    op.drop_table("project_members")
