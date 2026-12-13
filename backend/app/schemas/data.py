import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, Field

from app.models.enums import JobStatus, QuestionRelationType, SourceType
from app.schemas.common import ORMModel


class QuestionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    text: str = Field(min_length=1, max_length=50_000, description="Plain text or HTML (images, video)")
    text_format: Literal["text", "html"] | None = Field(default=None, description="Detected from the text when omitted")
    language: str = Field(default="en", pattern=r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")
    external_id: str | None = Field(default=None, max_length=255)
    reference_answer: str | None = Field(default=None, max_length=20_000)


class QuestionUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    text: str | None = Field(default=None, min_length=1, max_length=50_000)
    text_format: Literal["text", "html"] | None = None
    language: str | None = Field(default=None, pattern=r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")
    reference_answer: str | None = Field(default=None, max_length=20_000)


class QuestionOut(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    title: str | None
    text: str
    text_format: str
    language: str
    external_id: str | None
    reference_answer: str | None
    created_at: datetime


class QuestionSummary(QuestionOut):
    answer_count: int
    annotated_count: int
    languages: list[str]


class RelationCreate(BaseModel):
    source_question_id: uuid.UUID
    target_question_id: uuid.UUID
    relation_type: QuestionRelationType


class RelationOut(ORMModel):
    id: uuid.UUID
    source_question_id: uuid.UUID
    target_question_id: uuid.UUID
    relation_type: QuestionRelationType
    created_at: datetime


class QuestionGroup(BaseModel):
    """Questions connected by TRANSLATION or INSPIRED relations."""

    question_ids: list[uuid.UUID]
    languages: list[str]
    relation_types: list[QuestionRelationType]


class AnswerCreate(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)
    language: str | None = Field(default=None, pattern=r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")
    source_type: SourceType = SourceType.HUMAN
    source_model: str | None = Field(default=None, max_length=255)
    external_id: str | None = Field(default=None, max_length=255)
    metadata: dict[str, Any] = Field(default_factory=dict)
    label: Literal["OK", "BAD", "UNSURE"] | None = Field(default=None, description="Your own label for it (e.g. OK for a reference answer)")


class AnswersCreate(BaseModel):
    answers: list[AnswerCreate] = Field(min_length=1, max_length=5000)


class AnswerUpdate(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=20_000)
    language: str | None = Field(default=None, pattern=r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")
    source_type: SourceType | None = None
    source_model: str | None = None


class AnswerOut(ORMModel):
    id: uuid.UUID
    question_id: uuid.UUID
    text: str
    language: str
    source_type: SourceType
    source_model: str | None
    external_id: str | None
    is_duplicate: bool
    import_id: uuid.UUID | None = None
    metadata: dict[str, Any] = Field(validation_alias=AliasChoices("meta", "metadata"))
    created_at: datetime


class AnswerListItem(AnswerOut):
    consensus_label: str | None = None
    consensus_status: str = "none"
    my_label: str | None = None
    predicted_label: str | None = None
    confidence: float | None = None
    validation_status: str | None = None


class ImportOut(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    filename: str
    file_format: str
    mapping: dict[str, Any]
    options: dict[str, Any]
    status: JobStatus
    stats: dict[str, Any]
    errors: list[Any]
    job_id: uuid.UUID | None
    created_at: datetime
    completed_at: datetime | None


class ImportPreview(BaseModel):
    file_format: str
    columns: list[str]
    suggested_mapping: dict[str, str]
    question_count: int
    answer_count: int
    relation_count: int
    sample: list[dict[str, Any]]
    errors: list[dict[str, Any]]
    fields: list[str]


class DatasetStats(BaseModel):
    questions: int
    answers: int
    duplicates: int
    by_language: dict[str, int]
    by_source: dict[str, int]
    by_model: dict[str, int]
    answer_length: dict[str, float | None]
    per_question: list[dict[str, Any]]
