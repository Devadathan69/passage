"""Real project metadata workflows used by both transport adapters."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.orm import Session, sessionmaker

from passage.contracts.world import Project, ProjectCreate, ProjectList
from passage.persistence.models import ProjectRow
from passage.persistence.projects import ProjectRepository

from .errors import PassageError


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

    def create_project(self, request: ProjectCreate) -> Project:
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
            return to_contract(row)

    def get_project(self, project_id: UUID) -> Project:
        with self.sessions() as session:
            row = ProjectRepository(session).get(project_id)
            if row is None:
                raise PassageError(
                    404, "NOT_FOUND", "Project was not found.", project_id=project_id
                )
            return to_contract(row)

    def list_projects(self, *, limit: int, offset: int) -> ProjectList:
        with self.sessions() as session:
            rows = ProjectRepository(session).list(limit=limit + 1, offset=offset)
            return ProjectList(
                projects=[to_contract(row) for row in rows[:limit]],
                next_offset=offset + limit if len(rows) > limit else None,
            )
