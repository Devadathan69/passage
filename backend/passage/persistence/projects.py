"""Typed project read and insert operations within the caller's transaction."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import ProjectRow


class ProjectRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def insert(self, project: ProjectRow) -> None:
        self.session.add(project)
        self.session.flush()

    def get(self, project_id: UUID) -> ProjectRow | None:
        return self.session.get(ProjectRow, project_id)

    def list(self, *, limit: int, offset: int) -> list[ProjectRow]:
        query = (
            select(ProjectRow)
            .order_by(ProjectRow.created_at.desc(), ProjectRow.id)
            .offset(offset)
            .limit(limit)
        )
        return list(self.session.scalars(query))
