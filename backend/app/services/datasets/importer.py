"""Validate parsed records and write them to the database, with duplicate detection."""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.text import text_hash
from app.models import Annotation, AnnotationEvent, Answer, Question, QuestionRelation
from app.models.enums import AnnotationLabel, AnnotationOrigin, QuestionRelationType, SourceType
from app.services.datasets.parsers import ParsedDataset, looks_like_html

MAX_ANSWER_CHARS = 20_000
_LANG = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")
_SOURCE_ALIASES = {
    "human": SourceType.HUMAN,
    "person": SourceType.HUMAN,
    "student": SourceType.HUMAN,
    "llm": SourceType.LLM,
    "ai": SourceType.LLM,
    "model": SourceType.LLM,
    "machine": SourceType.LLM,
    "reference": SourceType.REFERENCE,
}

DUPLICATE_STRATEGIES = ("mark", "skip", "keep")


@dataclass
class ImportStats:
    questions_created: int = 0
    questions_matched: int = 0
    answers_created: int = 0
    answers_skipped_existing: int = 0
    answers_skipped_invalid: int = 0
    duplicates_found: int = 0
    duplicates_skipped: int = 0
    relations_created: int = 0
    labels_imported: int = 0
    errors: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if k != "errors"}


def _language(value: str | None, fallback: str) -> str:
    if not value:
        return fallback
    value = value.strip().lower().replace("_", "-")
    return value if _LANG.match(value) else fallback


def _source(value: str | None, model: str | None) -> SourceType:
    if value:
        return _SOURCE_ALIASES.get(value.strip().lower(), SourceType.UNKNOWN)
    return SourceType.LLM if model else SourceType.HUMAN


def import_dataset(
    session: Session,
    project_id: uuid.UUID,
    parsed: ParsedDataset,
    import_id: uuid.UUID | None = None,
    default_language: str = "en",
    duplicate_strategy: str = "mark",
    progress: Callable[[float, str], None] | None = None,
    user_id: uuid.UUID | None = None,
    system_name: str | None = None,
) -> ImportStats:
    """Write parsed questions/answers. Labels carried by the file become annotations of `user_id` with
    origin=imported. `system_name` marks every answer as output of that system (an LLM or other model)."""
    if duplicate_strategy not in DUPLICATE_STRATEGIES:
        raise ValueError(f"duplicate_strategy must be one of {DUPLICATE_STRATEGIES}")
    stats = ImportStats(errors=list(parsed.errors))
    existing_questions = list(session.scalars(select(Question).where(Question.project_id == project_id)))
    by_external = {q.external_id: q for q in existing_questions if q.external_id}
    by_text = {q.text.strip().casefold(): q for q in existing_questions}
    external_to_question: dict[str, Question] = {}

    total = max(1, parsed.answer_count)
    processed = 0
    for q_rec in parsed.questions:
        question = (by_external.get(q_rec.external_id) if q_rec.external_id else None) or by_text.get(
            q_rec.text.strip().casefold()
        )
        if question is None:
            question = Question(
                id=uuid.uuid4(),
                project_id=project_id,
                title=(q_rec.title or None) and q_rec.title[:300],
                text=q_rec.text.strip(),
                text_format="html" if looks_like_html(q_rec.text) else "text",
                language=_language(q_rec.language, default_language),
                external_id=q_rec.external_id,
                reference_answer=q_rec.reference_answer,
            )
            session.add(question)
            session.flush()
            stats.questions_created += 1
            by_text[question.text.casefold()] = question
            if question.external_id:
                by_external[question.external_id] = question
        else:
            stats.questions_matched += 1
        if q_rec.external_id:
            external_to_question[q_rec.external_id] = question

        existing = session.execute(
            select(Answer.external_id, Answer.text_hash).where(Answer.question_id == question.id)
        ).all()
        seen_external = {e for e, _ in existing if e}
        seen_hashes = {h for _, h in existing}
        new_rows = []
        labels: list[tuple[uuid.UUID, str]] = []
        for a_rec in q_rec.answers:
            processed += 1
            text = (a_rec.text or "").strip()
            where = {"question": q_rec.external_id or q_rec.text[:60], "row": a_rec.row}
            if not text:
                stats.answers_skipped_invalid += 1
                stats.errors.append({**where, "message": "Empty answer text"})
                continue
            if len(text) > MAX_ANSWER_CHARS:
                stats.answers_skipped_invalid += 1
                stats.errors.append({**where, "message": f"Answer longer than {MAX_ANSWER_CHARS} characters"})
                continue
            if a_rec.external_id and a_rec.external_id in seen_external:
                stats.answers_skipped_existing += 1
                continue
            digest = text_hash(text)
            is_dup = digest in seen_hashes
            if is_dup:
                stats.duplicates_found += 1
                if duplicate_strategy == "skip":
                    stats.duplicates_skipped += 1
                    continue
            seen_hashes.add(digest)
            if a_rec.external_id:
                seen_external.add(a_rec.external_id)
            answer_id = uuid.uuid4()
            if a_rec.label and user_id:
                labels.append((answer_id, a_rec.label))
            new_rows.append(
                {
                    "id": answer_id,
                    "question_id": question.id,
                    "text": text,
                    "text_hash": digest,
                    "language": _language(a_rec.language, question.language),
                    "source_type": SourceType.LLM if system_name else _source(a_rec.source, a_rec.model),
                    "source_model": system_name or a_rec.model,
                    "external_id": a_rec.external_id,
                    "is_duplicate": is_dup and duplicate_strategy == "mark",
                    "import_id": import_id,
                    "meta": a_rec.metadata or {},
                }
            )
        for start in range(0, len(new_rows), 1000):
            session.execute(
                Answer.__table__.insert(),
                [{**r, "metadata": r.pop("meta")} for r in new_rows[start : start + 1000]],
            )
        stats.answers_created += len(new_rows)
        if labels:
            _import_labels(session, project_id, user_id, labels)
            stats.labels_imported += len(labels)
        if progress:
            progress(processed / total, f"Imported {processed} / {total} answers")

    for rel in parsed.relations:
        src, dst = external_to_question.get(rel.source) or by_external.get(rel.source), external_to_question.get(
            rel.target
        ) or by_external.get(rel.target)
        if not src or not dst or src.id == dst.id or rel.relation_type not in QuestionRelationType.__members__:
            stats.errors.append({"relation": f"{rel.source}->{rel.target}", "message": "Relation skipped (unknown question or type)"})
            continue
        exists = session.scalar(
            select(QuestionRelation.id).where(
                QuestionRelation.source_question_id == src.id, QuestionRelation.target_question_id == dst.id
            )
        )
        if exists:
            continue
        session.add(
            QuestionRelation(source_question_id=src.id, target_question_id=dst.id, relation_type=QuestionRelationType(rel.relation_type))
        )
        stats.relations_created += 1
    session.flush()
    stats.errors = stats.errors[:500]
    return stats


def _import_labels(session: Session, project_id: uuid.UUID, user_id: uuid.UUID, labels: list[tuple[uuid.UUID, str]]) -> None:
    """Labels shipped with a dataset: one annotation per answer by the importing user, logged as one batch."""
    batch = uuid.uuid4()
    annotations, events = [], []
    for answer_id, label in labels:
        annotation_id = uuid.uuid4()
        annotations.append(
            {"id": annotation_id, "answer_id": answer_id, "annotator_id": user_id, "label": AnnotationLabel(label),
             "origin": AnnotationOrigin.IMPORTED, "comment": "Label from imported dataset"}
        )
        events.append(
            {"id": uuid.uuid4(), "annotation_id": annotation_id, "project_id": project_id, "answer_id": answer_id,
             "user_id": user_id, "batch_id": batch, "action": "set", "previous_label": None,
             "new_label": AnnotationLabel(label), "comment": "Label from imported dataset", "origin": "imported", "undone": False}
        )
    for start in range(0, len(annotations), 1000):
        session.execute(Annotation.__table__.insert(), annotations[start : start + 1000])
        session.execute(AnnotationEvent.__table__.insert(), events[start : start + 1000])
