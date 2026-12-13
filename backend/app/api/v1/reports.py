"""Dashboard statistics, audit log and CSV / JSON exports."""

import csv
import io
import json
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Query
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import func, select

from app.api.deps import DB, Viewer, paginate
from app.core.errors import NotFoundError
from app.models import Answer as AnswerModel
from app.models import AuditLog, EvaluationResult, EvaluationRun, Question, QuestionRelation, User
from app.schemas.common import Page
from app.services.annotations.service import annotations_by_answer, consensus_from_labels
from app.services.evaluation.dashboard import overview, system_scores
from app.services.evaluation.service import latest_run

router = APIRouter(tags=["reports"])


@router.get("/projects/{project_id}/stats/overview")
def stats_overview(access: Viewer, db: DB, question_ids: list[uuid.UUID] | None = Query(default=None)) -> dict:
    return overview(db, access.project.id, question_ids)


@router.get("/projects/{project_id}/systems")
def systems(
    access: Viewer, db: DB, question_ids: list[uuid.UUID] | None = Query(default=None), language: str | None = None
) -> dict:
    """Score per answer-generating system with its validation level (see services/evaluation/dashboard.py)."""
    return system_scores(db, access.project.id, question_ids, language)


@router.get("/projects/{project_id}/audit")
def audit_log(access: Viewer, db: DB, action: str | None = None, page: int = 1, page_size: int = 50) -> Page[dict]:
    offset, limit = paginate(page, page_size)
    query = select(AuditLog, User.username).outerjoin(User, User.id == AuditLog.user_id).where(AuditLog.project_id == access.project.id)
    if action:
        query = query.where(AuditLog.action.startswith(action))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.execute(query.order_by(AuditLog.timestamp.desc()).offset(offset).limit(limit)).all()
    items = [
        {
            "id": str(a.id),
            "timestamp": a.timestamp.isoformat(),
            "user": username,
            "action": a.action,
            "entity_type": a.entity_type,
            "entity_id": a.entity_id,
            "metadata": a.meta,
        }
        for a, username in rows
    ]
    return Page(items=items, total=total, page=page, page_size=limit)


# --------------------------------------------------------------------------------------------------- exports


def _filename(access, kind: str, fmt: str) -> str:
    slug = "".join(ch if ch.isalnum() else "-" for ch in access.project.name.lower()).strip("-")[:40] or "project"
    return f"lantern-{slug}-{kind}-{datetime.now(UTC):%Y%m%d-%H%M}.{fmt}"


def _csv_response(rows: list[dict], filename: str) -> StreamingResponse:
    buffer = io.StringIO()
    if rows:
        writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in row.items()})
    return StreamingResponse(
        iter([buffer.getvalue()]), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


def _json_response(payload, filename: str) -> Response:
    return Response(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/projects/{project_id}/exports/dataset")
def export_dataset(access: Viewer, db: DB, format: str = Query(default="json", pattern="^(json|csv)$")):
    """The dataset in Lantern's import format (JSON) or one row per answer (CSV), with consensus labels."""
    questions = list(db.scalars(select(Question).where(Question.project_id == access.project.id).order_by(Question.created_at)))
    qids = [q.id for q in questions]
    answers = list(db.scalars(select(AnswerModel).where(AnswerModel.question_id.in_(qids)).order_by(AnswerModel.created_at)))
    grouped = annotations_by_answer(db, qids)
    cons = {a.id: consensus_from_labels((lab, o) for _, lab, o in grouped.get(a.id, [])) for a in answers}
    if format == "csv":
        qmap = {q.id: q for q in questions}
        rows = [
            {
                "question_id": qmap[a.question_id].external_id or str(a.question_id),
                "question_text": qmap[a.question_id].text,
                "answer_id": a.external_id or str(a.id),
                "answer_text": a.text,
                "language": a.language,
                "source": a.source_type.value,
                "model": a.source_model or "",
                "consensus_label": cons[a.id].label.value if cons[a.id].label else "",
                "consensus_status": cons[a.id].status,
                "is_duplicate": a.is_duplicate,
            }
            for a in answers
        ]
        return _csv_response(rows, _filename(access, "dataset", "csv"))
    by_q: dict = {q.id: [] for q in questions}
    for a in answers:
        by_q[a.question_id].append(
            {
                "id": a.external_id or str(a.id),
                "text": a.text,
                "language": a.language,
                "source": a.source_type.value,
                "model": a.source_model,
                "consensus_label": cons[a.id].label.value if cons[a.id].label else None,
                "consensus_status": cons[a.id].status,
                **({"metadata": a.meta} if a.meta else {}),
            }
        )
    ext = {q.id: q.external_id or str(q.id) for q in questions}
    relations = db.scalars(select(QuestionRelation).where(QuestionRelation.source_question_id.in_(qids)))
    payload = {
        "exported_at": datetime.now(UTC).isoformat(),
        "project": access.project.name,
        "questions": [
            {"id": ext[q.id], "text": q.text, "language": q.language, "reference_answer": q.reference_answer, "answers": by_q[q.id]} for q in questions
        ],
        "relations": [{"source": ext[r.source_question_id], "target": ext.get(r.target_question_id), "type": r.relation_type.value} for r in relations],
    }
    return _json_response(payload, _filename(access, "dataset", "json"))


@router.get("/projects/{project_id}/exports/annotations")
def export_annotations(access: Viewer, db: DB, format: str = Query(default="csv", pattern="^(json|csv)$")):
    """Every annotator's current label for every answer (one row per annotator and answer)."""
    from app.models import Annotation

    rows = db.execute(
        select(Annotation, AnswerModel, Question, User.username)
        .join(AnswerModel, AnswerModel.id == Annotation.answer_id)
        .join(Question, Question.id == AnswerModel.question_id)
        .join(User, User.id == Annotation.annotator_id)
        .where(Question.project_id == access.project.id)
        .order_by(Question.created_at, AnswerModel.created_at)
    ).all()
    data = [
        {
            "question_id": q.external_id or str(q.id),
            "answer_id": a.external_id or str(a.id),
            "answer_text": a.text,
            "annotator": username,
            "label": ann.label.value,
            "origin": ann.origin.value,
            "comment": ann.comment or "",
            "updated_at": ann.updated_at.isoformat(),
        }
        for ann, a, q, username in rows
    ]
    if format == "csv":
        return _csv_response(data, _filename(access, "annotations", "csv"))
    return _json_response(data, _filename(access, "annotations", "json"))


@router.get("/projects/{project_id}/exports/evaluation")
def export_evaluation(
    access: Viewer,
    db: DB,
    run_id: uuid.UUID | None = None,
    question_id: uuid.UUID | None = None,
    format: str = Query(default="csv", pattern="^(json|csv)$"),
):
    """Predictions of one evaluation run (or the latest run of a question), with run parameters and metrics."""
    if run_id:
        run = db.get(EvaluationRun, run_id)
    elif question_id:
        run = latest_run(db, question_id)
    else:
        run = None
    if run is None or run.project_id != access.project.id:
        raise NotFoundError("Evaluation run not found; pass run_id or question_id")
    rows = db.execute(
        select(EvaluationResult, AnswerModel.text, AnswerModel.external_id)
        .join(AnswerModel, AnswerModel.id == EvaluationResult.answer_id)
        .where(EvaluationResult.evaluation_run_id == run.id)
    ).all()
    data = [
        {
            "answer_id": ext or str(r.answer_id),
            "answer_text": text,
            "validation_status": r.validation_status.value,
            "predicted_label": r.predicted_label.value if r.predicted_label else "",
            "confidence": r.confidence,
            "support_ok": r.support_ok,
            "support_bad": r.support_bad,
            "is_conflicting": r.is_conflicting,
            "reason": r.reason,
        }
        for r, text, ext in rows
    ]
    if format == "csv":
        return _csv_response(data, _filename(access, "evaluation", "csv"))
    return _json_response(
        {
            "evaluation_run_id": str(run.id),
            "question_id": str(run.question_id),
            "algorithm": run.algorithm,
            "embedding_model": run.embedding_model,
            "parameters": run.parameters,
            "metrics": run.metrics,
            "created_at": run.created_at.isoformat(),
            "results": data,
        },
        _filename(access, "evaluation", "json"),
    )
