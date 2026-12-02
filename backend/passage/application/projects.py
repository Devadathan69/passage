"""Real project metadata workflows used by both transport adapters."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.orm import Session, sessionmaker

from passage.contracts.world import Project, ProjectCreate, ProjectList
from passage.persistence.models import ProjectRow
from passage.persistence.platform import PlatformStore
from passage.persistence.projects import ProjectRepository


def to_contract(row: ProjectRow) -> Project:
    return Project(
        project_id=row.id,
        world_version=row.current_version,
        name=row.name,
        timezone=row.timezone,
        model_unit=row.model_unit,
        origin=tuple(row.origin),
        synthetic=row.synthetic,
        created_at=row.created_at,
    )


class ProjectService:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self.sessions = sessions

    def create_project(self, request: ProjectCreate, principal: str | None = None) -> Project:
        with self.sessions.begin() as session:
            row = ProjectRow(
                id=uuid4(),
                name=request.name,
                timezone=request.timezone,
                current_version=0,
                model_unit="m",
                origin=list(request.origin),
                synthetic=request.synthetic,
                created_at=datetime.now(UTC),
            )
            ProjectRepository(session).insert(row)
            if principal is not None:
                PlatformStore(session).grant_access(row.id, principal, "owner")
            return to_contract(row)

    def get_project(self, project_id: UUID, principal: str | None = None) -> Project:
        with self.sessions() as session:
            store = PlatformStore(session)
            store.ensure_access(project_id, principal)
            return store.get_project(project_id)

    def list_projects(self, *, limit: int, offset: int, principal: str | None = None) -> ProjectList:
        with self.sessions() as session:
            return PlatformStore(session).list_projects(principal, limit=limit, offset=offset)

    def grant_access(
        self, project_id: UUID, principal: str | None, member: str, role: str,
    ) -> None:
        with self.sessions.begin() as session:
            store = PlatformStore(session)
            store.get_project(project_id, lock=True)
            store.ensure_access(project_id, principal, owner=True)
            store.grant_access(project_id, member, role)
            store.audit(project_id, "MEMBERSHIP_UPDATED", principal=principal,
                        details={"member": member, "role": role})
