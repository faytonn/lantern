import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.models.enums import AnnotationLabel, JobStatus, JobType
from app.schemas.common import ORMModel


class JobOut(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    job_type: JobType
    status: JobStatus
    progress: float
    message: str | None
    payload: dict[str, Any]
    result: dict[str, Any]
    error_message: str | None
    attempts: int
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class EmbeddingRequest(BaseModel):
    model: str | None = None
    question_ids: list[uuid.UUID] | None = None
    force: bool = False
    then_project: bool = True


class EmbeddingModelInfo(BaseModel):
    name: str
    multilingual: bool
    is_default: bool


class SemanticSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    model: str | None = None
    question_ids: list[uuid.UUID] | None = None
    k: int = Field(default=20, ge=1, le=200)


class Neighbour(BaseModel):
    answer_id: uuid.UUID
    similarity: float
    text: str
    question_id: uuid.UUID
    language: str
    consensus_label: str | None = None


class ClusteringConfig(BaseModel):
    algorithm: Literal["hdbscan", "kmeans", "agglomerative"] = "hdbscan"
    parameters: dict[str, Any] | None = None


class ProjectionRequest(BaseModel):
    question_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    algorithm: Literal["umap", "pca", "tsne"] = "umap"
    parameters: dict[str, Any] | None = None
    random_seed: int = Field(default=42, ge=0, le=2**31 - 1)
    embedding_model: str | None = None
    name: str | None = Field(default=None, max_length=200)
    clustering: ClusteringConfig | None = ClusteringConfig()


class ProjectionSetOut(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    question_id: uuid.UUID | None
    question_ids: list[str]
    name: str | None
    algorithm: str
    parameters: dict[str, Any]
    random_seed: int
    embedding_model: str
    version: int
    status: JobStatus
    point_count: int
    quality: dict[str, Any]
    clustering: dict[str, Any]
    created_at: datetime


class ProjectionPoints(BaseModel):
    """Column-oriented so 10k points stay compact. Index i of every list describes the same answer."""

    projection_set_id: uuid.UUID
    answer_ids: list[uuid.UUID]
    x: list[float]
    y: list[float]
    cluster: list[int | None]
    question_index: list[int]
    question_ids: list[uuid.UUID]
    language: list[str]
    source_type: list[str]
    source_model: list[str | None]
    text: list[str]
    is_duplicate: list[bool]
    placed_later: list[bool] = []
    dataset_index: list[int] = []
    datasets: list[dict] = Field(default_factory=list, description="[{id, name}] indexed by dataset_index; id null = entered manually")


class AnnotationRequest(BaseModel):
    answer_ids: list[uuid.UUID] = Field(min_length=1, max_length=20_000)
    label: AnnotationLabel | None = Field(description="null removes your annotation")
    comment: str | None = Field(default=None, max_length=5000)


class AcceptPredictionsRequest(BaseModel):
    answer_ids: list[uuid.UUID] = Field(min_length=1, max_length=20_000)
    evaluation_run_id: uuid.UUID


class AnnotationResult(BaseModel):
    batch_id: uuid.UUID | None
    changed: int
    unchanged: int
    evaluation_job_ids: list[uuid.UUID] = []


class AnnotationState(BaseModel):
    """Column-oriented annotation state of every answer of the requested questions."""

    answer_ids: list[uuid.UUID]
    consensus_label: list[str | None]
    consensus_status: list[str]
    my_label: list[str | None]
    annotator_count: list[int]
    annotators: list[list[uuid.UUID]]
    user_label: list[str | None] | None = None


class AnnotationEventOut(ORMModel):
    id: uuid.UUID
    answer_id: uuid.UUID
    user_id: uuid.UUID
    username: str | None = None
    batch_id: uuid.UUID
    action: str
    previous_label: AnnotationLabel | None
    new_label: AnnotationLabel | None
    comment: str | None
    origin: str | None
    undone: bool
    timestamp: datetime
    batch_size: int | None = None
    answer_text: str | None = None


class AnnotationOut(BaseModel):
    annotator_id: uuid.UUID
    username: str
    label: AnnotationLabel
    origin: str
    comment: str | None
    updated_at: datetime


class EvaluationRequest(BaseModel):
    question_id: uuid.UUID
    embedding_model: str | None = None
    parameters: dict[str, Any] | None = None


class EvaluationRunOut(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    question_id: uuid.UUID
    algorithm: str
    embedding_model: str
    parameters: dict[str, Any]
    status: JobStatus
    metrics: dict[str, Any]
    trigger: str
    initiated_by: uuid.UUID | None
    created_at: datetime
    completed_at: datetime | None


class Predictions(BaseModel):
    evaluation_run_id: uuid.UUID | None
    created_at: datetime | None
    answer_ids: list[uuid.UUID]
    predicted_label: list[str | None]
    confidence: list[float]
    validation_status: list[str]
    is_conflicting: list[bool]


class AnswerDetail(BaseModel):
    answer: dict[str, Any]
    question: dict[str, Any]
    annotations: list[AnnotationOut]
    consensus: dict[str, Any]
    prediction: dict[str, Any] | None
    history: list[AnnotationEventOut]
