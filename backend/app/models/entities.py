"""ORM entities. UUID primary keys everywhere; all project data hangs off Project for isolation."""

import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.models.enums import (
    AnnotationLabel,
    AnnotationOrigin,
    JobStatus,
    JobType,
    ProjectRole,
    QuestionRelationType,
    SourceType,
    UserRole,
    ValidationStatus,
)


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _created() -> Mapped[datetime]:
    # clock_timestamp(), not now(): rows inserted in one transaction (an import) keep their insertion order.
    return mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp(), nullable=False)


def _enum(enum_cls: type, name: str) -> Enum:
    return Enum(enum_cls, name=name, values_callable=lambda e: [m.value for m in e], native_enum=False, length=32)


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = _uuid_pk()
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(128))
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(_enum(UserRole, "user_role"), default=UserRole.USER, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = _created()


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    owner: Mapped[User] = relationship()


class ProjectMember(Base):
    __tablename__ = "project_members"

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[ProjectRole] = mapped_column(_enum(ProjectRole, "project_role"), nullable=False)
    created_at: Mapped[datetime] = _created()

    user: Mapped[User] = relationship()


class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (
        UniqueConstraint("project_id", "external_id", name="uq_question_external_id"),
        Index("ix_questions_project", "project_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str | None] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text, nullable=False)
    # "html" questions may embed images or video; the frontend sanitises before rendering.
    text_format: Mapped[str] = mapped_column(String(8), default="text", server_default="text", nullable=False)
    language: Mapped[str] = mapped_column(String(16), default="en", nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(255))
    reference_answer: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()


class QuestionRelation(Base):
    __tablename__ = "question_relations"
    __table_args__ = (
        UniqueConstraint("source_question_id", "target_question_id", name="uq_question_relation_pair"),
        CheckConstraint("source_question_id <> target_question_id", name="ck_question_relation_not_self"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    source_question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), nullable=False)
    target_question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), nullable=False)
    relation_type: Mapped[QuestionRelationType] = mapped_column(
        _enum(QuestionRelationType, "question_relation_type"), nullable=False
    )
    created_at: Mapped[datetime] = _created()


class Answer(Base):
    __tablename__ = "answers"
    __table_args__ = (
        UniqueConstraint("question_id", "external_id", name="uq_answer_external_id"),
        Index("ix_answers_question", "question_id"),
        Index("ix_answers_question_hash", "question_id", "text_hash"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    text_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    language: Mapped[str] = mapped_column(String(16), default="en", nullable=False)
    source_type: Mapped[SourceType] = mapped_column(_enum(SourceType, "source_type"), default=SourceType.HUMAN, nullable=False)
    source_model: Mapped[str | None] = mapped_column(String(255))
    external_id: Mapped[str | None] = mapped_column(String(255))
    is_duplicate: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    import_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("dataset_imports.id", ondelete="SET NULL"))
    meta: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = _created()


class DatasetImport(Base):
    """Import history: one row per uploaded file or manual batch."""

    __tablename__ = "dataset_imports"

    id: Mapped[uuid.UUID] = _uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_format: Mapped[str] = mapped_column(String(16), nullable=False)
    mapping: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    options: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    status: Mapped[JobStatus] = mapped_column(_enum(JobStatus, "import_status"), default=JobStatus.PENDING, nullable=False)
    stats: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    errors: Mapped[list[Any]] = mapped_column(JSONB, default=list, nullable=False)
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("processing_jobs.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _created()
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Embedding(Base):
    """One vector per (answer, model). The column is dimension-less so several models can coexist;
    partial HNSW indexes per common dimensionality are created in the migration."""

    __tablename__ = "embeddings"
    __table_args__ = (
        UniqueConstraint("answer_id", "model_name", name="uq_embedding_answer_model"),
        Index("ix_embeddings_model", "model_name"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    answer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("answers.id", ondelete="CASCADE"), nullable=False)
    model_name: Mapped[str] = mapped_column(String(255), nullable=False)
    model_version: Mapped[str] = mapped_column(String(255), nullable=False)
    vector: Mapped[Any] = mapped_column(Vector(), nullable=False)
    dimensions: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = _created()


class ProjectionSet(Base):
    __tablename__ = "projection_sets"
    __table_args__ = (
        UniqueConstraint("project_id", "scope_key", "version", name="uq_projection_version"),
        Index("ix_projection_sets_project", "project_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    # Primary question; NULL when the projection spans several questions (e.g. a translation group).
    question_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"))
    question_ids: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    scope_key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str | None] = mapped_column(String(200))
    algorithm: Mapped[str] = mapped_column(String(32), nullable=False)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    random_seed: Mapped[int] = mapped_column(Integer, nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[JobStatus] = mapped_column(_enum(JobStatus, "projection_status"), default=JobStatus.PENDING, nullable=False)
    point_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    quality: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    clustering: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _created()


class ProjectionPoint(Base):
    __tablename__ = "projection_points"
    __table_args__ = (
        UniqueConstraint("projection_set_id", "answer_id", name="uq_projection_point_answer"),
        Index("ix_projection_points_set", "projection_set_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    projection_set_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projection_sets.id", ondelete="CASCADE"), nullable=False)
    embedding_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("embeddings.id", ondelete="CASCADE"), nullable=False)
    answer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("answers.id", ondelete="CASCADE"), nullable=False)
    x: Mapped[float] = mapped_column(Float, nullable=False)
    y: Mapped[float] = mapped_column(Float, nullable=False)
    cluster_id: Mapped[int | None] = mapped_column(Integer)
    cluster_probability: Mapped[float | None] = mapped_column(Float)
    # Added after the projection was computed (positioned by its neighbours, see projections/placement.py).
    placed_later: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)


class Annotation(Base):
    """The current label one annotator gives one answer. Each annotator owns their own row, so
    nobody's judgement overwrites anyone else's. History lives in AnnotationEvent."""

    __tablename__ = "annotations"
    __table_args__ = (
        UniqueConstraint("answer_id", "annotator_id", name="uq_annotation_answer_annotator"),
        Index("ix_annotations_answer", "answer_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    answer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("answers.id", ondelete="CASCADE"), nullable=False)
    annotator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    label: Mapped[AnnotationLabel] = mapped_column(_enum(AnnotationLabel, "annotation_label"), nullable=False)
    origin: Mapped[AnnotationOrigin] = mapped_column(
        _enum(AnnotationOrigin, "annotation_origin"), default=AnnotationOrigin.MANUAL, nullable=False
    )
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    annotator: Mapped[User] = relationship()


class AnnotationEvent(Base):
    """Append-only log of label changes. `batch_id` groups one (bulk) operation so it can be undone as a unit."""

    __tablename__ = "annotation_events"
    __table_args__ = (
        Index("ix_annotation_events_answer", "answer_id"),
        Index("ix_annotation_events_user_batch", "user_id", "batch_id"),
        Index("ix_annotation_events_project_time", "project_id", "timestamp"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    annotation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("annotations.id", ondelete="SET NULL"))
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    answer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("answers.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    batch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)  # set | remove | undo
    previous_label: Mapped[AnnotationLabel | None] = mapped_column(_enum(AnnotationLabel, "annotation_label"))
    new_label: Mapped[AnnotationLabel | None] = mapped_column(_enum(AnnotationLabel, "annotation_label"))
    previous_comment: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    origin: Mapped[str | None] = mapped_column(String(32))
    undone: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user: Mapped[User] = relationship()


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"
    __table_args__ = (Index("ix_evaluation_runs_scope", "project_id", "question_id", "created_at"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), nullable=False)
    algorithm: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(255), nullable=False)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    status: Mapped[JobStatus] = mapped_column(_enum(JobStatus, "evaluation_status"), default=JobStatus.PENDING, nullable=False)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    trigger: Mapped[str] = mapped_column(String(32), default="manual", nullable=False)
    initiated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _created()
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditSample(Base):
    """A uniformly random sample of answers that had no human label when it was drawn.

    Labelling it gives an unbiased estimate of prediction accuracy on the unlabelled population, unlike
    leave-one-out on hand-picked (often cluster-labelled, homogeneous) answers.
    """

    __tablename__ = "audit_samples"
    __table_args__ = (Index("ix_audit_samples_question", "question_id", "created_at"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), nullable=False)
    answer_ids: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    population: Mapped[int] = mapped_column(Integer, nullable=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _created()


class EvaluationResult(Base):
    __tablename__ = "evaluation_results"
    __table_args__ = (
        UniqueConstraint("evaluation_run_id", "answer_id", name="uq_evaluation_result_answer"),
        Index("ix_evaluation_results_run", "evaluation_run_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    evaluation_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False)
    answer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("answers.id", ondelete="CASCADE"), nullable=False)
    predicted_label: Mapped[AnnotationLabel | None] = mapped_column(_enum(AnnotationLabel, "annotation_label"))
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    support_ok: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    support_bad: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    is_conflicting: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(64))
    nearest_neighbors: Mapped[list[Any]] = mapped_column(JSONB, default=list, nullable=False)
    validation_status: Mapped[ValidationStatus] = mapped_column(
        _enum(ValidationStatus, "validation_status"), nullable=False
    )


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (
        Index("ix_processing_jobs_status", "status", "created_at"),
        Index("ix_processing_jobs_project", "project_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    job_type: Mapped[JobType] = mapped_column(_enum(JobType, "job_type"), nullable=False)
    status: Mapped[JobStatus] = mapped_column(_enum(JobStatus, "job_status"), default=JobStatus.PENDING, nullable=False)
    progress: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    message: Mapped[str | None] = mapped_column(String(500))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _created()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_project_time", "project_id", "timestamp"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64))
    meta: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, default=dict, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user: Mapped[User | None] = relationship()
