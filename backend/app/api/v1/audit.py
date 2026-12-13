"""Random audit samples: draw, inspect, and their unbiased accuracy estimate."""

import random
import uuid

from fastapi import APIRouter, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import DB, Annotator, Viewer
from app.core.errors import NotFoundError, ValidationFailed
from app.models import Annotation, Answer, AuditSample, Question
from app.services import audit as audit_log
from app.services.annotations.service import consensus_for_answers
from app.services.evaluation.service import latest_run

router = APIRouter(tags=["evaluation"])


class AuditRequest(BaseModel):
    size: int = Field(default=30, ge=5, le=500)
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)


def _question(db, project_id: uuid.UUID, question_id: uuid.UUID) -> Question:
    q = db.get(Question, question_id)
    if q is None or q.project_id != project_id:
        raise NotFoundError("Question not found")
    return q


@router.post("/projects/{project_id}/questions/{question_id}/audit-samples", status_code=status.HTTP_201_CREATED)
def draw_audit_sample(question_id: uuid.UUID, body: AuditRequest, access: Annotator, db: DB) -> dict:
    q = _question(db, access.project.id, question_id)
    labelled = select(Annotation.answer_id)
    population = list(
        db.scalars(select(Answer.id).where(Answer.question_id == q.id, Answer.id.not_in(labelled)).order_by(Answer.id))
    )
    if len(population) < body.size:
        raise ValidationFailed(f"Only {len(population)} unlabelled answers left; draw a smaller sample")
    seed = body.seed if body.seed is not None else random.SystemRandom().randrange(2**31)
    chosen = random.Random(seed).sample(population, body.size)
    sample = AuditSample(
        project_id=access.project.id,
        question_id=q.id,
        answer_ids=[str(a) for a in chosen],
        population=len(population),
        seed=seed,
        created_by=access.user.id,
    )
    db.add(sample)
    db.flush()
    audit_log.record(db, "audit.draw", "audit_sample", sample.id, user_id=access.user.id, project_id=access.project.id, size=body.size)
    db.commit()
    return latest_audit_sample(question_id, access, db)


@router.get("/projects/{project_id}/questions/{question_id}/audit-samples/latest")
def latest_audit_sample(question_id: uuid.UUID, access: Viewer, db: DB) -> dict:
    q = _question(db, access.project.id, question_id)
    sample = db.scalars(
        select(AuditSample).where(AuditSample.question_id == q.id).order_by(AuditSample.created_at.desc()).limit(1)
    ).first()
    if sample is None:
        return {"sample": None, "items": [], "labelled": 0, "report": None}
    ids = [uuid.UUID(a) for a in sample.answer_ids]
    answers = {a.id: a for a in db.scalars(select(Answer).where(Answer.id.in_(ids)))}
    cons = consensus_for_answers(db, ids)
    mine = dict(
        db.execute(select(Annotation.answer_id, Annotation.label).where(Annotation.annotator_id == access.user.id, Annotation.answer_id.in_(ids))).all()
    )
    items = [
        {
            "answer_id": str(a),
            "text": answers[a].text,
            "language": answers[a].language,
            "source_type": answers[a].source_type.value,
            "source_model": answers[a].source_model,
            "consensus_label": cons[a].label.value if cons[a].label else None,
            "my_label": mine[a].value if a in mine else None,
        }
        for a in ids
        if a in answers
    ]
    run = latest_run(db, q.id)
    report = (run.metrics or {}).get("audit") if run else None
    if report and report.get("audit_sample_id") != str(sample.id):
        report = None
    return {
        "sample": {"id": str(sample.id), "size": len(ids), "population": sample.population, "seed": sample.seed, "created_at": sample.created_at.isoformat()},
        "items": items,
        "labelled": sum(1 for i in items if i["consensus_label"] in ("OK", "BAD")),
        "report": report,
    }
