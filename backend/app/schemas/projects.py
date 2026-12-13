import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import ProjectRole
from app.schemas.auth import UserBrief
from app.schemas.common import ORMModel


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    settings: dict[str, Any] | None = None


class ProjectOut(ORMModel):
    id: uuid.UUID
    name: str
    description: str | None
    owner_id: uuid.UUID
    settings: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class ProjectSummary(ProjectOut):
    my_role: ProjectRole
    question_count: int
    answer_count: int
    annotated_count: int
    member_count: int
    last_activity_at: datetime | None


class MemberOut(ORMModel):
    user: UserBrief
    role: ProjectRole
    created_at: datetime


class MemberAdd(BaseModel):
    login: str = Field(description="Username or email of an existing user")
    role: ProjectRole = ProjectRole.ANNOTATOR


class MemberUpdate(BaseModel):
    role: ProjectRole
