"""Projection sets: versioned, reproducible 2D layouts of one embedding model's vectors."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import ProjectionPoint, ProjectionSet
from app.models.enums import JobStatus
from app.services.clustering.service import apply_clustering
from app.services.embeddings.service import load_matrix
from app.services.projections.reducers import projection_quality, reduce_to_2d, resolve_parameters

ProgressFn = Callable[[float, str], None]


def scope_key(question_ids: Sequence[uuid.UUID]) -> str:
    joined = ",".join(sorted(str(q) for q in question_ids))
    return hashlib.sha256(joined.encode()).hexdigest()[:32]


def create_projection_set(
    session: Session,
    project_id: uuid.UUID,
    question_ids: Sequence[uuid.UUID],
    algorithm: str,
    parameters: dict | None,
    seed: int,
    embedding_model: str,
    user_id: uuid.UUID | None,
    name: str | None = None,
    clustering: dict | None = None,
) -> ProjectionSet:
    params = resolve_parameters(algorithm, parameters)
    key = scope_key(question_ids)
    version = (
        session.scalar(
            select(func.max(ProjectionSet.version)).where(
                ProjectionSet.project_id == project_id, ProjectionSet.scope_key == key
            )
        )
        or 0
    ) + 1
    ps = ProjectionSet(
        id=uuid.uuid4(),
        project_id=project_id,
        question_id=question_ids[0] if len(question_ids) == 1 else None,
        question_ids=[str(q) for q in question_ids],
        scope_key=key,
        name=name,
        algorithm=algorithm,
        parameters=params,
        random_seed=seed,
        embedding_model=embedding_model,
        version=version,
        status=JobStatus.PENDING,
        clustering={"requested": clustering} if clustering else {},
        created_by=user_id,
    )
    session.add(ps)
    session.flush()
    return ps


def compute_projection(session: Session, ps: ProjectionSet, progress: ProgressFn | None = None) -> dict:
    ps.status = JobStatus.RUNNING
    session.commit()
    question_ids = [uuid.UUID(q) for q in ps.question_ids]
    data = load_matrix(session, question_ids, ps.embedding_model)
    if not data.answer_ids:
        raise ValueError(f"No embeddings with model {ps.embedding_model} for this scope. Generate embeddings first.")
    if progress:
        progress(0.1, f"Projecting {len(data.answer_ids)} answers with {ps.algorithm.upper()}")
    coords, used = reduce_to_2d(data.matrix, ps.algorithm, dict(ps.parameters), ps.random_seed)
    ps.parameters = used
    if progress:
        progress(0.6, "Measuring projection quality")
    ps.quality = projection_quality(data.matrix, coords, ps.random_seed)

    session.execute(delete(ProjectionPoint).where(ProjectionPoint.projection_set_id == ps.id))
    rows = [
        {
            "id": uuid.uuid4(),
            "projection_set_id": ps.id,
            "embedding_id": emb_id,
            "answer_id": ans_id,
            "x": float(x),
            "y": float(y),
        }
        for ans_id, emb_id, (x, y) in zip(data.answer_ids, data.embedding_ids, coords, strict=True)
    ]
    for start in range(0, len(rows), 2000):
        session.execute(ProjectionPoint.__table__.insert(), rows[start : start + 2000])
    ps.point_count = len(rows)
    session.flush()

    requested = (ps.clustering or {}).get("requested")
    if requested is not None:
        if progress:
            progress(0.75, "Clustering")
        apply_clustering(
            session, ps, requested.get("algorithm", "hdbscan"), requested.get("parameters"), data=data
        )
    ps.status = JobStatus.COMPLETED
    session.flush()
    return {"projection_set_id": str(ps.id), "points": len(rows), "quality": ps.quality, "completed_at": datetime.now(UTC).isoformat()}
