"""Annotation operations: individual and bulk labelling, removal, undo, consensus.

Rules:
- Every annotator owns one row per answer, so one person's judgement never overwrites another's.
- Each operation is one transaction and one `batch_id`; all its events are undone together.
- Machine predictions never become annotations here. Accepting a prediction is an explicit human action
  recorded with origin=accepted_prediction.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationFailed
from app.models import Annotation, AnnotationEvent, Answer, Question
from app.models.enums import AnnotationLabel, AnnotationOrigin

MAX_BULK = 20_000


@dataclass
class AnnotationOutcome:
    batch_id: uuid.UUID | None
    changed: int
    unchanged: int
    question_ids: set[uuid.UUID]


def _project_answers(session: Session, project_id: uuid.UUID, answer_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, uuid.UUID]:
    """answer_id -> question_id, only for answers in this project. Raises if any id is foreign or unknown."""
    unique = list(dict.fromkeys(answer_ids))
    if not unique:
        raise ValidationFailed("No answers selected")
    if len(unique) > MAX_BULK:
        raise ValidationFailed(f"At most {MAX_BULK} answers can be annotated at once")
    rows = session.execute(
        select(Answer.id, Answer.question_id)
        .join(Question, Question.id == Answer.question_id)
        .where(Question.project_id == project_id, Answer.id.in_(unique))
    ).all()
    found = {r[0]: r[1] for r in rows}
    missing = [str(a) for a in unique if a not in found]
    if missing:
        raise NotFoundError("Some answers do not exist in this project", details={"answer_ids": missing[:20]})
    return found


def apply_annotations(
    session: Session,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    answer_ids: Sequence[uuid.UUID],
    label: AnnotationLabel | None,
    comment: str | None = None,
    origin: AnnotationOrigin = AnnotationOrigin.MANUAL,
) -> AnnotationOutcome:
    """Set (label given) or remove (label None) this user's annotation on every answer. Caller commits."""
    answers = _project_answers(session, project_id, answer_ids)
    existing = {
        a.answer_id: a
        for a in session.scalars(
            select(Annotation)
            .where(Annotation.annotator_id == user_id, Annotation.answer_id.in_(list(answers)))
            .with_for_update()
        )
    }
    batch_id = uuid.uuid4()
    changed = unchanged = 0
    events: list[AnnotationEvent] = []
    for answer_id in answers:
        current = existing.get(answer_id)
        if label is None:
            if current is None:
                unchanged += 1
                continue
            events.append(
                AnnotationEvent(
                    annotation_id=None,
                    project_id=project_id,
                    answer_id=answer_id,
                    user_id=user_id,
                    batch_id=batch_id,
                    action="remove",
                    previous_label=current.label,
                    new_label=None,
                    previous_comment=current.comment,
                    comment=None,
                    origin=current.origin.value,
                )
            )
            session.delete(current)
            changed += 1
            continue

        new_comment = comment if comment is not None else (current.comment if current else None)
        if current is not None and current.label == label and current.comment == new_comment:
            unchanged += 1
            continue
        if current is None:
            current = Annotation(
                id=uuid.uuid4(), answer_id=answer_id, annotator_id=user_id, label=label, comment=new_comment, origin=origin
            )
            session.add(current)
            previous_label = previous_comment = None
        else:
            previous_label, previous_comment = current.label, current.comment
            current.label, current.comment, current.origin = label, new_comment, origin
        events.append(
            AnnotationEvent(
                annotation_id=current.id,
                project_id=project_id,
                answer_id=answer_id,
                user_id=user_id,
                batch_id=batch_id,
                action="set",
                previous_label=previous_label,
                new_label=label,
                previous_comment=previous_comment,
                comment=new_comment,
                origin=origin.value,
            )
        )
        changed += 1
    session.flush()
    session.add_all(events)
    session.flush()
    question_ids = {answers[e.answer_id] for e in events}
    return AnnotationOutcome(batch_id if events else None, changed, unchanged, question_ids)


def undo_last(session: Session, project_id: uuid.UUID, user_id: uuid.UUID) -> AnnotationOutcome:
    """Revert this user's most recent operation in the project (LIFO). Caller commits."""
    last = session.execute(
        select(AnnotationEvent.batch_id)
        .where(
            AnnotationEvent.project_id == project_id,
            AnnotationEvent.user_id == user_id,
            AnnotationEvent.action.in_(["set", "remove"]),
            AnnotationEvent.undone.is_(False),
        )
        .order_by(AnnotationEvent.timestamp.desc())
        .limit(1)
    ).scalar_one_or_none()
    if last is None:
        raise NotFoundError("Nothing to undo", code="nothing_to_undo")

    events = list(session.scalars(select(AnnotationEvent).where(AnnotationEvent.batch_id == last)))
    answer_ids = [e.answer_id for e in events]
    current = {
        a.answer_id: a
        for a in session.scalars(
            select(Annotation)
            .where(Annotation.annotator_id == user_id, Annotation.answer_id.in_(answer_ids))
            .with_for_update()
        )
    }
    undo_batch = uuid.uuid4()
    for event in events:
        row = current.get(event.answer_id)
        if event.previous_label is None:
            if row is not None:
                session.delete(row)
            annotation_id = None
        elif row is None:
            row = Annotation(
                id=uuid.uuid4(),
                answer_id=event.answer_id,
                annotator_id=user_id,
                label=event.previous_label,
                comment=event.previous_comment,
                origin=AnnotationOrigin(event.origin or "manual"),
            )
            session.add(row)
            annotation_id = row.id
        else:
            row.label, row.comment = event.previous_label, event.previous_comment
            annotation_id = row.id
        session.add(
            AnnotationEvent(
                annotation_id=annotation_id,
                project_id=project_id,
                answer_id=event.answer_id,
                user_id=user_id,
                batch_id=undo_batch,
                action="undo",
                previous_label=event.new_label,
                new_label=event.previous_label,
                previous_comment=event.comment,
                comment=event.previous_comment,
                origin=event.origin,
            )
        )
    session.execute(update(AnnotationEvent).where(AnnotationEvent.batch_id == last).values(undone=True))
    session.flush()
    question_ids = set(
        session.scalars(select(Answer.question_id).where(Answer.id.in_(answer_ids)).distinct())
    )
    return AnnotationOutcome(undo_batch, len(events), 0, question_ids)


# ---------------------------------------------------------------------------------------------- consensus


@dataclass
class Consensus:
    """Aggregate of all annotators' current labels for one answer.

    status: none | single | agreement | conflict
    label: the agreed label; None when nobody labelled or annotators disagree on OK vs BAD.
    UNSURE votes never break agreement between OK votes (or BAD votes), but an answer with only UNSURE votes
    has label UNSURE.
    """

    status: str
    label: AnnotationLabel | None
    counts: dict[str, int]
    annotators: int
    manual_only: bool


def consensus_from_labels(labels: Iterable[tuple[AnnotationLabel, AnnotationOrigin]]) -> Consensus:
    labels = list(labels)
    counts = {lab.value: 0 for lab in AnnotationLabel}
    for lab, _ in labels:
        counts[lab.value] += 1
    n = len(labels)
    manual_only = all(o in (AnnotationOrigin.MANUAL, AnnotationOrigin.IMPORTED) for _, o in labels)
    if n == 0:
        return Consensus("none", None, counts, 0, True)
    decisive = {lab for lab, _ in labels if lab != AnnotationLabel.UNSURE}
    if len(decisive) > 1:
        return Consensus("conflict", None, counts, n, manual_only)
    label = next(iter(decisive)) if decisive else AnnotationLabel.UNSURE
    return Consensus("single" if n == 1 else "agreement", label, counts, n, manual_only)


def consensus_for_answers(session: Session, answer_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, Consensus]:
    grouped: dict[uuid.UUID, list[tuple[AnnotationLabel, AnnotationOrigin]]] = defaultdict(list)
    for chunk_start in range(0, len(answer_ids), 5000):
        chunk = list(answer_ids[chunk_start : chunk_start + 5000])
        for answer_id, label, origin in session.execute(
            select(Annotation.answer_id, Annotation.label, Annotation.origin).where(Annotation.answer_id.in_(chunk))
        ):
            grouped[answer_id].append((label, origin))
    return {a: consensus_from_labels(grouped.get(a, [])) for a in answer_ids}


def annotations_by_answer(
    session: Session, question_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[tuple[uuid.UUID, AnnotationLabel, AnnotationOrigin]]]:
    """answer_id -> [(annotator_id, label, origin)] for every annotated answer of the questions."""
    out: dict[uuid.UUID, list] = defaultdict(list)
    for answer_id, annotator_id, label, origin in session.execute(
        select(Annotation.answer_id, Annotation.annotator_id, Annotation.label, Annotation.origin)
        .join(Answer, Answer.id == Annotation.answer_id)
        .where(Answer.question_id.in_(list(question_ids)))
    ):
        out[answer_id].append((annotator_id, label, origin))
    return out
