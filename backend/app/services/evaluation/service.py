"""Evaluation runs: predictions for every answer of a question plus holdout metrics."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import Answer, AuditSample, EvaluationResult, EvaluationRun
from app.models.enums import AnnotationLabel, AnnotationOrigin, JobStatus, ValidationStatus
from app.services.annotations.service import annotations_by_answer, consensus_from_labels
from app.services.embeddings.service import load_matrix
from app.services.evaluation import knn
from app.services.evaluation.metrics import binary_report, calibration, wilson_interval

ProgressFn = Callable[[float, str], None]

ALGORITHM = "weighted_knn"


def run_evaluation(session: Session, run: EvaluationRun, progress: ProgressFn | None = None) -> dict:
    params = knn.resolve_params(run.parameters)
    data = load_matrix(session, [run.question_id], run.embedding_model)
    n = len(data.answer_ids)
    all_answers = list(session.scalars(select(Answer.id).where(Answer.question_id == run.question_id)))
    if progress:
        progress(0.05, f"Loaded {n} embeddings")

    annotations = annotations_by_answer(session, [run.question_id])
    consensus = {a: consensus_from_labels((lab, origin) for _, lab, origin in rows) for a, rows in annotations.items()}

    labels = np.array([None] * n, dtype=object)
    manual = np.zeros(n, dtype=bool)
    for i, answer_id in enumerate(data.answer_ids):
        c = consensus.get(answer_id)
        if c and c.label in (AnnotationLabel.OK, AnnotationLabel.BAD):
            labels[i] = c.label.value
            manual[i] = c.manual_only
    ref_rows = np.where(labels != None)[0]  # noqa: E711 - elementwise comparison on an object array
    ref_labels = labels[ref_rows].astype(str)

    # ---------------------------------------------------------------- predictions for every embedded answer
    preds = knn.predict(data.matrix, np.arange(n), ref_rows, ref_labels, params, exclude_self=True)
    if progress:
        progress(0.6, "Predictions computed")

    # ---------------------------------------------------------------- holdout evaluation on manual labels
    holdout_rows = ref_rows[manual[ref_rows]]
    if params["holdout"] == "loo":
        holdout_preds = [preds[int(r)] for r in holdout_rows]  # already leave-one-out
        holdout_desc = "leave-one-out over manually labelled answers"
    else:
        rng = np.random.default_rng(int(params["seed"]))
        size = int(round(len(holdout_rows) * float(params["holdout"])))
        held = np.sort(rng.choice(holdout_rows, size=size, replace=False)) if size else np.array([], dtype=int)
        keep = ~np.isin(ref_rows, held)
        holdout_preds = knn.predict(data.matrix, held, ref_rows[keep], ref_labels[keep], params, exclude_self=True)
        holdout_rows = held
        holdout_desc = f"seeded random split: {size} manually labelled answers hidden from the references"
    y_true = [str(labels[r]) for r in holdout_rows]
    y_pred = [p.label for p in holdout_preds]
    report = binary_report(y_true, y_pred)
    covered = [(p.confidence, p.label == t) for p, t in zip(holdout_preds, y_true, strict=True) if p.label]
    report["calibration"] = calibration([c for c, _ in covered], [ok for _, ok in covered])
    report["holdout_method"] = holdout_desc
    audit = _audit_report(session, run, data, labels, ref_rows, ref_labels, params)

    # ---------------------------------------------------------------- persist results
    session.execute(delete(EvaluationResult).where(EvaluationResult.evaluation_run_id == run.id))
    rows = []
    status_counts: dict[str, int] = {}
    for answer_id, pred in zip(data.answer_ids, preds, strict=True):
        c = consensus.get(answer_id)
        if c and c.status == "conflict":
            status = ValidationStatus.HUMAN_CONFLICT
        elif c and c.label in (AnnotationLabel.OK, AnnotationLabel.BAD):
            status = ValidationStatus.HUMAN_VERIFIED
        elif c and c.label == AnnotationLabel.UNSURE:
            status = ValidationStatus.UNCERTAIN
        elif pred.reason == "insufficient_references":
            status = ValidationStatus.UNANNOTATED
        elif pred.label is None:
            status = ValidationStatus.UNCERTAIN
        else:
            status = ValidationStatus.PREDICTED
        status_counts[status.value] = status_counts.get(status.value, 0) + 1
        rows.append(
            {
                "id": uuid.uuid4(),
                "evaluation_run_id": run.id,
                "answer_id": answer_id,
                "predicted_label": AnnotationLabel(pred.label) if pred.label else None,
                "confidence": pred.confidence,
                "support_ok": pred.support_ok,
                "support_bad": pred.support_bad,
                "is_conflicting": pred.conflicting,
                "reason": "human_unsure" if (c and c.label == AnnotationLabel.UNSURE) else pred.reason,
                "nearest_neighbors": [
                    {"answer_id": str(data.answer_ids[r]), "similarity": s, "label": lab} for r, s, lab in pred.neighbours[:10]
                ],
                "validation_status": status,
            }
        )
    for start in range(0, len(rows), 2000):
        session.execute(EvaluationResult.__table__.insert(), rows[start : start + 2000])

    histogram = np.histogram([p.confidence for p in preds if p.support_ok + p.support_bad > 0], bins=10, range=(0, 1))[0]
    metrics = {
        "answers_total": len(all_answers),
        "answers_embedded": n,
        "answers_without_embedding": len(all_answers) - n,
        "references": int(len(ref_rows)),
        "references_ok": int((ref_labels == "OK").sum()),
        "references_bad": int((ref_labels == "BAD").sum()),
        "status_counts": status_counts,
        "predicted_ok": sum(1 for r in rows if r["validation_status"] == ValidationStatus.PREDICTED and r["predicted_label"] == AnnotationLabel.OK),
        "predicted_bad": sum(1 for r in rows if r["validation_status"] == ValidationStatus.PREDICTED and r["predicted_label"] == AnnotationLabel.BAD),
        "confidence_histogram": {"bins": [round(x, 1) for x in np.linspace(0, 1, 11).tolist()], "counts": histogram.tolist()},
        "holdout": report,
        "audit": audit,
        "excluded_from_holdout": int(len(ref_rows) - manual[ref_rows].sum()),
    }
    run.metrics = metrics
    run.status = JobStatus.COMPLETED
    run.completed_at = datetime.now(UTC)
    if progress:
        progress(1.0, "Evaluation complete")
    return metrics


def _audit_report(session: Session, run: EvaluationRun, data, labels, ref_rows, ref_labels, params) -> dict | None:
    """Score the latest random audit sample with the WHOLE sample hidden from the references.

    Only audit answers that now carry a human OK/BAD consensus count. Because the sample was drawn uniformly from
    answers that were unlabelled at the time, this estimates accuracy on the unlabelled population without the
    selection bias of leave-one-out on hand-picked labels.
    """
    sample = session.scalars(
        select(AuditSample).where(AuditSample.question_id == run.question_id).order_by(AuditSample.created_at.desc()).limit(1)
    ).first()
    if sample is None:
        return None
    index = data.index_of()
    rows = [index[uuid.UUID(a)] for a in sample.answer_ids if uuid.UUID(a) in index]
    audit_set = set(rows)
    labelled = np.array([r for r in rows if labels[r] is not None], dtype=int)
    keep = np.array([r not in audit_set for r in ref_rows], dtype=bool)
    preds = knn.predict(data.matrix, labelled, ref_rows[keep], ref_labels[keep], params, exclude_self=True) if len(labelled) else []
    y_true = [str(labels[r]) for r in labelled]
    y_pred = [p.label for p in preds]
    report = binary_report(y_true, y_pred)
    correct = report["confusion"]["tp"] + report["confusion"]["tn"]
    report.update(
        {
            "audit_sample_id": str(sample.id),
            "sample_size": len(sample.answer_ids),
            "population": sample.population,
            "labelled": len(labelled),
            "accuracy_ci95": wilson_interval(correct, report["covered"]),
            "accuracy_all_ci95": wilson_interval(correct, report["evaluated"]),
            "method": f"random sample of {len(sample.answer_ids)} answers unlabelled when drawn (seed {sample.seed}); "
            "the whole sample is hidden from the references",
        }
    )
    return report


def latest_run(session: Session, question_id: uuid.UUID, embedding_model: str | None = None) -> EvaluationRun | None:
    query = select(EvaluationRun).where(
        EvaluationRun.question_id == question_id, EvaluationRun.status == JobStatus.COMPLETED
    )
    if embedding_model:
        query = query.where(EvaluationRun.embedding_model == embedding_model)
    return session.scalars(query.order_by(EvaluationRun.created_at.desc()).limit(1)).first()


__all__ = ["ALGORITHM", "AnnotationOrigin", "latest_run", "run_evaluation"]
