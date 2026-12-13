"""Request dependencies: current user and project-level authorization.

Authorization is enforced here, on the backend, for every project-scoped route. A user who is not a member of a
project gets 404 (not 403) so project ids do not leak.
"""

import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Path
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import ForbiddenError, NotFoundError, UnauthorizedError
from app.core.security import decode_access_token
from app.models import Project, ProjectMember, User
from app.models.enums import ProjectRole, UserRole

bearer = HTTPBearer(auto_error=False)

DB = Annotated[Session, Depends(get_db)]

_RANK = {ProjectRole.VIEWER: 0, ProjectRole.ANNOTATOR: 1, ProjectRole.OWNER: 2}


def get_current_user(
    db: DB, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> User:
    if credentials is None:
        raise UnauthorizedError("Not authenticated")
    user_id = decode_access_token(credentials.credentials)
    if user_id is None:
        raise UnauthorizedError("Invalid or expired token")
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise UnauthorizedError("User not found or inactive")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


@dataclass
class ProjectAccess:
    project: Project
    user: User
    role: ProjectRole

    def require(self, role: ProjectRole) -> None:
        if _RANK[self.role] < _RANK[role]:
            raise ForbiddenError(f"This action needs the '{role.value}' role in the project")


def _load_access(db: Session, project_id: uuid.UUID, user: User) -> ProjectAccess:
    project = db.get(Project, project_id)
    if project is None:
        raise NotFoundError("Project not found")
    role = db.scalar(
        select(ProjectMember.role).where(ProjectMember.project_id == project_id, ProjectMember.user_id == user.id)
    )
    if role is None:
        if user.role == UserRole.ADMIN:
            role = ProjectRole.OWNER
        else:
            raise NotFoundError("Project not found")
    return ProjectAccess(project, user, role)


def project_viewer(db: DB, user: CurrentUser, project_id: Annotated[uuid.UUID, Path()]) -> ProjectAccess:
    return _load_access(db, project_id, user)


def project_annotator(db: DB, user: CurrentUser, project_id: Annotated[uuid.UUID, Path()]) -> ProjectAccess:
    access = _load_access(db, project_id, user)
    access.require(ProjectRole.ANNOTATOR)
    return access


def project_owner(db: DB, user: CurrentUser, project_id: Annotated[uuid.UUID, Path()]) -> ProjectAccess:
    access = _load_access(db, project_id, user)
    access.require(ProjectRole.OWNER)
    return access


Viewer = Annotated[ProjectAccess, Depends(project_viewer)]
Annotator = Annotated[ProjectAccess, Depends(project_annotator)]
Owner = Annotated[ProjectAccess, Depends(project_owner)]


def paginate(page: int, page_size: int) -> tuple[int, int]:
    page = max(1, page)
    page_size = max(1, min(500, page_size))
    return (page - 1) * page_size, page_size
