"""Dashboard statistics. Everything is counted from stored data; each block states its denominator."""

from __future__ import annotations

import itertools
import uuid
from collections import Counter, defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AnnotationEvent, Answer, EvaluationResult, Question, User
from app.services.annotations.service import annotations_by_answer, consensus_from_labels
from app.services.evaluation.metrics import binary_report, cohens_kappa, fleiss_kappa
from app.services.evaluation.service import latest_run

STATUS_KEYS = ("human_ok", "human_bad", "human_unsure", "human_conflict", "predicted_ok", "predicted_bad", "uncertain", "unannotated")


def _bucket() -> dict[str, int]:
    return {"total": 0, **{k: 0 for k in STATUS_KEYS}}


def _questions(session: Session, project_id: uuid.UUID, question_ids: list[uuid.UUID] | None) -> list[Question]:
    query = select(Question).where(Question.project_id == project_id).order_by(Question.created_at)
    if question_ids:
        query = query.where(Question.id.in_(question_ids))
    return list(session.scalars(query))


def answer_statuses(session: Session, questions: list[Question]) -> tuple[list[tuple], dict]:
    """One row per answer: (answer_id, question_id, language, source_type, source_model, status_key, confidence).

    status_key is one of STATUS_KEYS: a human consensus wins over a prediction; a prediction counts only when the
    latest evaluation run committed to it (confidence above threshold, no conflict).
    """
    qids = [q.id for q in questions]
    answers = session.execute(
        select(Answer.id, Answer.question_id, Answer.language, Answer.source_type, Answer.source_model).where(Answer.question_id.in_(qids))
    ).all()
    grouped = annotations_by_answer(session, qids)
    predictions: dict[uuid.UUID, tuple[str | None, float, str]] = {}
    runs = {}
    for q in questions:
        run = latest_run(session, q.id)
        if run is None:
            continue
        runs[q.id] = run
        for aid, label, conf, status in session.execute(
            select(EvaluationResult.answer_id, EvaluationResult.predicted_label, EvaluationResult.confidence, EvaluationResult.validation_status).where(
                EvaluationResult.evaluation_run_id == run.id
            )
        ):
            predictions[aid] = (label.value if label else None, conf, status.value)
    rows = []
    for aid, qid, lang, source, model in answers:
        c = consensus_from_labels((lab, o) for _, lab, o in grouped.get(aid, []))
        pred = predictions.get(aid)
        conf = None
        if c.status == "conflict":
            key = "human_conflict"
        elif c.label is not None:
            key = f"human_{c.label.value.lower()}"
        elif pred and pred[2] == "predicted" and pred[0]:
            key = f"predicted_{pred[0].lower()}"
            conf = pred[1]
        elif pred and pred[2] == "uncertain":
            key = "uncertain"
        else:
            key = "unannotated"
        rows.append((aid, qid, lang, source.value, model, key, conf))
    return rows, {"grouped": grouped, "runs": runs}


def system_scores(session: Session, project_id: uuid.UUID, question_ids: list[uuid.UUID] | None = None, language: str | None = None) -> dict:
    """Score every answer-generating system (an LLM model name, or human answers without a model).

    For each system, over all its answers in scope (n):
      validated   = answers with a human OK/BAD consensus
      estimated   = answers without one but with a confident similarity-based prediction
      unscored    = everything else (unsure, conflicting, uncertain prediction, nothing to compare with)
      score       = (human OK + predicted OK) / (validated + estimated)      - share correct among scored answers
      validation_level = validated / n                                      - how much of the score rests on human labels
      score_lower / score_upper = OK share over n with every unscored answer counted BAD / OK
    Predictions are recomputed after every annotation, so scores update as annotators label more answers.
    """
    rows, _ = answer_statuses(session, _questions(session, project_id, question_ids))
    systems: dict[str, dict] = defaultdict(_bucket)
    for _, _, lang, source, model, key, _ in rows:
        if (language and lang != language) or source == "reference":
            continue
        name = model or ("human answers" if source == "human" else f"{source} (no model)")
        systems[name]["total"] += 1
        systems[name][key] += 1
    out = []
    for name, b in systems.items():
        n = b["total"]
        validated = b["human_ok"] + b["human_bad"]
        estimated = b["predicted_ok"] + b["predicted_bad"]
        ok = b["human_ok"] + b["predicted_ok"]
        scored = validated + estimated
        unscored = n - scored
        out.append(
            {
                "system": name,
                **b,
                "validated": validated,
                "estimated": estimated,
                "unscored": unscored,
                "score": round(ok / scored, 4) if scored else None,
                "validation_level": round(validated / n, 4) if n else None,
                "scored_share": round(scored / n, 4) if n else None,
                "score_lower": round(ok / n, 4) if n else None,
                "score_upper": round((ok + unscored) / n, 4) if n else None,
            }
        )
    out.sort(key=lambda r: (r["score"] is None, -(r["score"] or 0)))
    return {
        "systems": out,
        "language": language,
        "definitions": {
            "score": "(human OK + predicted OK) / (validated + estimated answers)",
            "validation_level": "answers with a human OK/BAD consensus / all answers of the system",
            "bounds": "OK share over all answers with unscored answers counted BAD (lower) or OK (upper)",
        },
    }


def overview(session: Session, project_id: uuid.UUID, question_ids: list[uuid.UUID] | None = None) -> dict:
    questions = _questions(session, project_id, question_ids)
    rows, ctx = answer_statuses(session, questions)
    grouped, runs = ctx["grouped"], ctx["runs"]

    totals = _bucket()
    by_language: dict[str, dict] = defaultdict(_bucket)
    by_source: dict[str, dict] = defaultdict(_bucket)
    by_model: dict[str, dict] = defaultdict(_bucket)
    by_question: dict[uuid.UUID, dict] = defaultdict(_bucket)
    confidences: list[float] = []
    for _, qid, lang, source, model, key, conf in rows:
        if conf is not None:
            confidences.append(conf)
        for bucket in (totals, by_language[lang], by_source[source], by_model[model or "(none)"], by_question[qid]):
            bucket["total"] += 1
            bucket[key] += 1

    human = sum(totals[k] for k in ("human_ok", "human_bad", "human_unsure", "human_conflict"))
    predicted = totals["predicted_ok"] + totals["predicted_bad"]
    n = totals["total"] or 1
    hist = Counter(min(9, int(c * 10)) for c in confidences)

    # Holdout metrics pooled over questions: confusion counts are summed, then metrics recomputed.
    y_true: list[str] = []
    y_pred: list[str | None] = []
    holdout_by_question = []
    for q in questions:
        run = runs.get(q.id)
        if not run:
            continue
        h = run.metrics.get("holdout", {})
        a = run.metrics.get("audit") or {}
        holdout_by_question.append(
            {
                "question_id": str(q.id),
                "question": q.text,
                "evaluation_run_id": str(run.id),
                **{k: h.get(k) for k in ("evaluated", "covered", "coverage", "accuracy", "macro_f1")},
                "audit": {k: a.get(k) for k in ("sample_size", "labelled", "evaluated", "covered", "coverage", "accuracy", "accuracy_ci95", "accuracy_all", "accuracy_all_ci95")} if a else None,
            }
        )
        conf = h.get("confusion") or {}
        y_true += ["OK"] * (conf.get("tp", 0) + conf.get("fn", 0)) + ["BAD"] * (conf.get("tn", 0) + conf.get("fp", 0))
        y_pred += ["OK"] * conf.get("tp", 0) + ["BAD"] * conf.get("fn", 0) + ["BAD"] * conf.get("tn", 0) + ["OK"] * conf.get("fp", 0)
        unc = h.get("uncertain", 0)
        y_true += ["OK"] * unc  # label of uncertain items does not matter for the pooled counts below
        y_pred += [None] * unc
    pooled = binary_report(y_true, y_pred) if y_true else None
    if pooled:
        pooled.pop("per_class", None)

    question_text = {q.id: q.text for q in questions}
    return {
        "denominators": {
            "answers": "all answers in scope",
            "coverage": "answers with a human label or a confident prediction / all answers",
            "holdout": "manually labelled answers, each predicted from the others (leave-one-out) unless a split was configured",
        },
        "totals": {
            **totals,
            "human_annotated": human,
            "predicted": predicted,
            "human_coverage": round(human / n, 4),
            "coverage": round((human + predicted) / n, 4),
        },
        "confidence_histogram": {"bins": [i / 10 for i in range(11)], "counts": [hist.get(i, 0) for i in range(10)], "denominator": "answers with a committed prediction"},
        "by_language": dict(by_language),
        "by_source": dict(by_source),
        "by_model": dict(by_model),
        "by_question": [{"question_id": str(qid), "question": question_text[qid], **b} for qid, b in by_question.items()],
        "holdout": {"pooled": pooled, "by_question": holdout_by_question},
        "agreement": agreement(session, grouped),
        "activity": activity(session, project_id),
    }


def agreement(session: Session, grouped: dict) -> dict:
    """Inter-annotator agreement over answers labelled by at least two people."""
    per_annotator: dict[uuid.UUID, dict[uuid.UUID, str]] = defaultdict(dict)
    item_counts = []
    conflicts = 0
    for aid, rows in grouped.items():
        for uid, label, _ in rows:
            per_annotator[uid][aid] = label.value
        if len(rows) >= 2:
            item_counts.append(Counter(label.value for _, label, _ in rows))
            if consensus_from_labels((lab, o) for _, lab, o in rows).status == "conflict":
                conflicts += 1
    names = dict(session.execute(select(User.id, User.username).where(User.id.in_(list(per_annotator)))).all()) if per_annotator else {}
    pairs = []
    for a, b in itertools.combinations(sorted(per_annotator, key=str), 2):
        shared = sorted(set(per_annotator[a]) & set(per_annotator[b]), key=str)
        if not shared:
            continue
        la = [per_annotator[a][x] for x in shared]
        lb = [per_annotator[b][x] for x in shared]
        pairs.append(
            {
                "annotators": [names.get(a, str(a)), names.get(b, str(b))],
                "shared_items": len(shared),
                "raw_agreement": round(sum(1 for x, y in zip(la, lb, strict=True) if x == y) / len(shared), 4),
                "cohens_kappa": cohens_kappa(la, lb),
            }
        )
    return {
        "annotators": [{"user_id": str(uid), "username": names.get(uid, str(uid)), "labels": len(items)} for uid, items in per_annotator.items()],
        "multi_annotated_items": len(item_counts),
        "conflicts": conflicts,
        "fleiss": fleiss_kappa(item_counts),
        "pairs": pairs,
        "note": "Categories: OK, BAD, UNSURE. Only answers with two or more annotators count.",
    }


def activity(session: Session, project_id: uuid.UUID) -> dict:
    """Annotation effort: operations, answers touched per operation (bulk vs individual), labels per day."""
    rows = session.execute(
        select(AnnotationEvent.batch_id, AnnotationEvent.user_id, func.count(), func.min(AnnotationEvent.timestamp))
        .where(AnnotationEvent.project_id == project_id, AnnotationEvent.action == "set")
        .group_by(AnnotationEvent.batch_id, AnnotationEvent.user_id)
    ).all()
    sizes = [r[2] for r in rows]
    per_day: Counter = Counter()
    for _, _, n, ts in rows:
        per_day[ts.date().isoformat()] += n
    bulk = [s for s in sizes if s > 1]
    return {
        "operations": len(sizes),
        "labels_set": sum(sizes),
        "bulk_operations": len(bulk),
        "labels_from_bulk": sum(bulk),
        "mean_answers_per_operation": round(sum(sizes) / len(sizes), 2) if sizes else None,
        "per_day": [{"date": d, "labels": per_day[d]} for d in sorted(per_day)],
    }
