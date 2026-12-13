from enum import StrEnum


class UserRole(StrEnum):
    ADMIN = "admin"
    USER = "user"


class ProjectRole(StrEnum):
    """owner: everything. annotator: read + annotate + run jobs. viewer: read only."""

    OWNER = "owner"
    ANNOTATOR = "annotator"
    VIEWER = "viewer"


class SourceType(StrEnum):
    HUMAN = "human"
    LLM = "llm"
    UNKNOWN = "unknown"
    # Known-correct reference answers and known-wrong "anti-answers" given with a question: labelled seeds
    # that let predictions start before anyone has annotated.
    REFERENCE = "reference"


class QuestionRelationType(StrEnum):
    INDEPENDENT = "INDEPENDENT"
    TRANSLATION = "TRANSLATION"
    INSPIRED = "INSPIRED"


class AnnotationLabel(StrEnum):
    OK = "OK"
    BAD = "BAD"
    UNSURE = "UNSURE"


class AnnotationOrigin(StrEnum):
    MANUAL = "manual"
    # A person looked at a machine prediction and explicitly accepted it. Still a human judgement,
    # but recorded separately so it can be excluded from holdout evaluation.
    ACCEPTED_PREDICTION = "accepted_prediction"
    # Labels that came with an imported dataset ("label" / "mark" fields). Human judgements made outside Lantern.
    IMPORTED = "imported"


class ValidationStatus(StrEnum):
    HUMAN_VERIFIED = "human_verified"
    HUMAN_CONFLICT = "human_conflict"
    PREDICTED = "predicted"
    UNCERTAIN = "uncertain"
    UNANNOTATED = "unannotated"


class JobType(StrEnum):
    IMPORT = "import"
    EMBEDDING = "embedding"
    PROJECTION = "projection"
    CLUSTERING = "clustering"
    EVALUATION = "evaluation"


class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
