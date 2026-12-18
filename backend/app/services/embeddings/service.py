"""Embedding generation, storage and retrieval.

Vectors are stored per (answer, model). Generation skips answers whose stored `content_hash` still matches,
so re-running is cheap and only changed or new answers are encoded.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.text import content_hash, embedding_text
from app.models import Answer, Embedding, Question
from app.services.embeddings.encoders import get_encoder

ProgressFn = Callable[[float, str], None]


@dataclass
class EmbeddingStats:
    model_name: str
    model_version: str
    dimensions: int
    total: int
    generated: int
    skipped: int


def generate_embeddings(
    session: Session,
    project_id: uuid.UUID,
    model_name: str,
    question_ids: Sequence[uuid.UUID] | None = None,
    force: bool = False,
    progress: ProgressFn | None = None,
) -> EmbeddingStats:
    settings = get_settings()
    encoder = get_encoder(model_name)

    query = (
        select(Answer.id, Answer.text, Embedding.content_hash)
        .join(Question, Question.id == Answer.question_id)
        .outerjoin(Embedding, (Embedding.answer_id == Answer.id) & (Embedding.model_name == model_name))
        .where(Question.project_id == project_id)
        .order_by(Answer.id)
    )
    if question_ids:
        query = query.where(Answer.question_id.in_(list(question_ids)))
    rows = session.execute(query).all()

    # The model sees the cleaned text (see embedding_text); the hash covers exactly that input.
    cleaned = [(answer_id, embedding_text(text), stored_hash) for answer_id, text, stored_hash in rows]
    todo = [
        (answer_id, text, content_hash(model_name, text))
        for answer_id, text, stored_hash in cleaned
        if force or stored_hash != content_hash(model_name, text)
    ]
    total = len(rows)
    if progress:
        progress(0.0, f"{len(todo)} of {total} answers need embeddings")

    batch = max(1, settings.embedding_batch_size)
    for start in range(0, len(todo), batch):
        chunk = todo[start : start + batch]
        vectors = encoder.encode([text for _, text, _ in chunk], batch_size=batch)
        values = [
            {
                "id": uuid.uuid4(),
                "answer_id": answer_id,
                "model_name": model_name,
                "model_version": encoder.version,
                "vector": vector,
                "dimensions": encoder.dimensions,
                "content_hash": digest,
            }
            for (answer_id, _, digest), vector in zip(chunk, vectors, strict=True)
        ]
        stmt = insert(Embedding).values(values)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_embedding_answer_model",
            set_={
                "vector": stmt.excluded.vector,
                "model_version": stmt.excluded.model_version,
                "dimensions": stmt.excluded.dimensions,
                "content_hash": stmt.excluded.content_hash,
                "created_at": func.now(),
            },
        )
        session.execute(stmt)
        session.commit()
        if progress:
            done = start + len(chunk)
            progress(done / len(todo), f"Embedded {done} / {len(todo)} answers")

    return EmbeddingStats(
        model_name=model_name,
        model_version=encoder.version,
        dimensions=encoder.dimensions,
        total=total,
        generated=len(todo),
        skipped=total - len(todo),
    )


@dataclass
class EmbeddingMatrix:
    answer_ids: list[uuid.UUID]
    embedding_ids: list[uuid.UUID]
    matrix: np.ndarray  # (n, d), rows L2-normalised

    def index_of(self) -> dict[uuid.UUID, int]:
        return {answer_id: i for i, answer_id in enumerate(self.answer_ids)}


def load_matrix(session: Session, question_ids: Sequence[uuid.UUID], model_name: str) -> EmbeddingMatrix:
    """Load the stored vectors of every answer of the given questions, for one model only."""
    rows = session.execute(
        select(Embedding.answer_id, Embedding.id, Embedding.vector)
        .join(Answer, Answer.id == Embedding.answer_id)
        .where(Answer.question_id.in_(list(question_ids)), Embedding.model_name == model_name)
        .order_by(Answer.created_at, Answer.id)
    ).all()
    if not rows:
        return EmbeddingMatrix([], [], np.zeros((0, 0), dtype=np.float32))
    matrix = np.vstack([np.asarray(r[2], dtype=np.float32) for r in rows])
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1
    return EmbeddingMatrix([r[0] for r in rows], [r[1] for r in rows], matrix / norms)


def embedding_coverage(session: Session, project_id: uuid.UUID) -> list[dict]:
    """Per-model counts of embedded answers in a project."""
    total = session.scalar(
        select(func.count(Answer.id)).join(Question).where(Question.project_id == project_id)
    ) or 0
    rows = session.execute(
        select(
            Embedding.model_name,
            func.max(Embedding.model_version),
            func.max(Embedding.dimensions),
            func.count(Embedding.id),
            func.max(Embedding.created_at),
        )
        .join(Answer, Answer.id == Embedding.answer_id)
        .join(Question, Question.id == Answer.question_id)
        .where(Question.project_id == project_id)
        .group_by(Embedding.model_name)
    ).all()
    return [
        {
            "model_name": name,
            "model_version": version,
            "dimensions": dims,
            "embedded": count,
            "total_answers": total,
            "last_generated_at": last,
        }
        for name, version, dims, count, last in rows
    ]


# Partial HNSW indexes exist for these dimensionalities (see the initial migration).
INDEXED_DIMENSIONS = (384, 768)


def nearest_neighbours(
    session: Session,
    vector: np.ndarray,
    model_name: str,
    question_ids: Sequence[uuid.UUID],
    k: int = 10,
    exclude_answer_id: uuid.UUID | None = None,
) -> list[tuple[uuid.UUID, float]]:
    """Cosine nearest neighbours via pgvector. Only vectors from the same model are compared."""
    dims = int(vector.shape[0])
    column = Embedding.vector
    if dims in INDEXED_DIMENSIONS:
        # Casting to the fixed-size type lets Postgres use the matching partial HNSW index.
        from pgvector.sqlalchemy import Vector
        from sqlalchemy import cast

        column = cast(Embedding.vector, Vector(dims))
    distance = column.cosine_distance(vector.tolist())
    query = (
        select(Embedding.answer_id, distance.label("distance"))
        .join(Answer, Answer.id == Embedding.answer_id)
        .where(
            Embedding.model_name == model_name,
            Embedding.dimensions == dims,
            Answer.question_id.in_(list(question_ids)),
        )
        .order_by(distance)
        .limit(k + (1 if exclude_answer_id else 0))
    )
    results = [(answer_id, 1.0 - float(d)) for answer_id, d in session.execute(query).all()]
    if exclude_answer_id:
        results = [r for r in results if r[0] != exclude_answer_id]
    return results[:k]
