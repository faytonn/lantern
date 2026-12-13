import json
import uuid
from collections import defaultdict
from typing import Annotated

from fastapi import APIRouter, File, Form, Query, UploadFile, status
from sqlalchemy import func, or_, select

from app.api.deps import DB, Annotator, Owner, Viewer, paginate
from app.core.config import get_settings
from app.core.errors import ConflictError, NotFoundError, ValidationFailed
from app.core.text import text_hash
from app.models import (
    Annotation,
    Answer,
    DatasetImport,
    EvaluationResult,
    Question,
    QuestionRelation,
)
from app.models.enums import AnnotationLabel, QuestionRelationType, SourceType
from app.schemas.common import Message, Page
from app.schemas.data import (
    AnswerListItem,
    AnswerOut,
    AnswersCreate,
    AnswerUpdate,
    DatasetStats,
    ImportOut,
    ImportPreview,
    QuestionCreate,
    QuestionGroup,
    QuestionOut,
    QuestionSummary,
    QuestionUpdate,
    RelationCreate,
    RelationOut,
)
from app.services import audit, jobs
from app.services.annotations.service import apply_annotations, consensus_for_answers
from app.services.datasets.parsers import FIELDS, ParseError, detect_format, looks_like_html, parse_dataset
from app.services.datasets.service import start_import
from app.services.evaluation.service import latest_run

router = APIRouter(tags=["datasets"])


async def _read_upload(file: UploadFile) -> bytes:
    limit = get_settings().max_upload_mb * 1024 * 1024
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise ValidationFailed(f"File larger than {get_settings().max_upload_mb} MB")
    if not content:
        raise ValidationFailed("File is empty")
    return content


def _parse_mapping(mapping: str | None) -> dict | None:
    if not mapping:
        return None
    try:
        value = json.loads(mapping)
    except json.JSONDecodeError as exc:
        raise ValidationFailed("mapping must be a JSON object") from exc
    if not isinstance(value, dict):
        raise ValidationFailed("mapping must be a JSON object")
    return {k: v for k, v in value.items() if v}


# ------------------------------------------------------------------------------------------------ imports


@router.post("/projects/{project_id}/imports/preview", response_model=ImportPreview)
async def preview_import(
    access: Viewer,
    file: Annotated[UploadFile, File()],
    mapping: Annotated[str | None, Form()] = None,
    file_format: Annotated[str | None, Form()] = None,
) -> ImportPreview:
    content = await _read_upload(file)
    try:
        parsed = parse_dataset(file.filename or "upload", content, _parse_mapping(mapping), file_format)
    except ParseError as exc:
        raise ValidationFailed(str(exc)) from exc
    sample = []
    for q in parsed.questions[:5]:
        for a in q.answers[:4]:
            sample.append(
                {
                    "question_id": q.external_id,
                    "question_text": q.text,
                    "answer_id": a.external_id,
                    "answer_text": a.text,
                    "language": a.language or q.language,
                    "source": a.source,
                    "model": a.model,
                }
            )
    return ImportPreview(
        file_format=parsed.file_format,
        columns=parsed.columns,
        suggested_mapping=parsed.mapping,
        question_count=len(parsed.questions),
        answer_count=parsed.answer_count,
        relation_count=len(parsed.relations),
        sample=sample[:12],
        errors=parsed.errors[:50],
        fields=list(FIELDS),
    )


@router.post("/projects/{project_id}/imports", response_model=ImportOut, status_code=status.HTTP_202_ACCEPTED)
async def create_import(
    access: Annotator,
    db: DB,
    file: Annotated[UploadFile, File()],
    mapping: Annotated[str | None, Form(description="JSON object: lantern field -> column name")] = None,
    options: Annotated[str | None, Form(description="JSON: duplicate_strategy, default_language, auto_pipeline, embedding_model")] = None,
    file_format: Annotated[str | None, Form()] = None,
) -> DatasetImport:
    content = await _read_upload(file)
    fmt = file_format or detect_format(file.filename or "", content)
    parsed_mapping = _parse_mapping(mapping)
    try:
        parse_dataset(file.filename or "upload", content, parsed_mapping, fmt)  # validate before queueing
        opts = json.loads(options) if options else {}
        record, job = start_import(db, access.project.id, access.user.id, file.filename or "upload", content, fmt, parsed_mapping, opts)
    except (ParseError, json.JSONDecodeError) as exc:
        raise ValidationFailed(str(exc)) from exc
    audit.record(db, "import.start", "import", record.id, user_id=access.user.id, project_id=access.project.id, filename=record.filename)
    db.commit()
    jobs.dispatch_inline_if_configured([job.id])
    db.refresh(record)
    return record


@router.get("/projects/{project_id}/imports", response_model=list[ImportOut])
def list_imports(access: Viewer, db: DB) -> list[DatasetImport]:
    return list(db.scalars(select(DatasetImport).where(DatasetImport.project_id == access.project.id).order_by(DatasetImport.created_at.desc())))


@router.get("/projects/{project_id}/imports/{import_id}", response_model=ImportOut)
def get_import(import_id: uuid.UUID, access: Viewer, db: DB) -> DatasetImport:
    record = db.get(DatasetImport, import_id)
    if record is None or record.project_id != access.project.id:
        raise NotFoundError("Import not found")
    return record


# ---------------------------------------------------------------------------------------------- questions


def _get_question(db, project_id: uuid.UUID, question_id: uuid.UUID) -> Question:
    q = db.get(Question, question_id)
    if q is None or q.project_id != project_id:
        raise NotFoundError("Question not found")
    return q


@router.get("/projects/{project_id}/questions", response_model=list[QuestionSummary])
def list_questions(access: Viewer, db: DB) -> list[QuestionSummary]:
    questions = list(db.scalars(select(Question).where(Question.project_id == access.project.id).order_by(Question.created_at, Question.text)))
    ids = [q.id for q in questions]
    counts = dict(db.execute(select(Answer.question_id, func.count()).where(Answer.question_id.in_(ids)).group_by(Answer.question_id)).all())
    annotated = dict(
        db.execute(
            select(Answer.question_id, func.count(func.distinct(Annotation.answer_id)))
            .join(Annotation, Annotation.answer_id == Answer.id)
            .where(Answer.question_id.in_(ids))
            .group_by(Answer.question_id)
        ).all()
    )
    langs: dict[uuid.UUID, list[str]] = defaultdict(list)
    for qid, lang in db.execute(select(Answer.question_id, Answer.language).where(Answer.question_id.in_(ids)).distinct()):
        langs[qid].append(lang)
    return [
        QuestionSummary(
            **QuestionOut.model_validate(q).model_dump(),
            answer_count=counts.get(q.id, 0),
            annotated_count=annotated.get(q.id, 0),
            languages=sorted(langs.get(q.id, [])),
        )
        for q in questions
    ]


@router.post("/projects/{project_id}/questions", response_model=QuestionOut, status_code=status.HTTP_201_CREATED)
def create_question(body: QuestionCreate, access: Annotator, db: DB) -> Question:
    if body.external_id and db.scalar(select(Question.id).where(Question.project_id == access.project.id, Question.external_id == body.external_id)):
        raise ConflictError("A question with this external id already exists")
    data = body.model_dump()
    data["text_format"] = data["text_format"] or ("html" if looks_like_html(body.text) else "text")
    q = Question(project_id=access.project.id, **data)
    db.add(q)
    db.flush()
    audit.record(db, "question.create", "question", q.id, user_id=access.user.id, project_id=access.project.id)
    db.commit()
    return q


@router.get("/projects/{project_id}/questions/{question_id}", response_model=QuestionOut)
def get_question(question_id: uuid.UUID, access: Viewer, db: DB) -> Question:
    return _get_question(db, access.project.id, question_id)


@router.patch("/projects/{project_id}/questions/{question_id}", response_model=QuestionOut)
def update_question(question_id: uuid.UUID, body: QuestionUpdate, access: Annotator, db: DB) -> Question:
    q = _get_question(db, access.project.id, question_id)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(q, key, value)
    if body.text is not None and body.text_format is None:
        q.text_format = "html" if looks_like_html(body.text) else "text"
    audit.record(db, "question.update", "question", q.id, user_id=access.user.id, project_id=access.project.id)
    db.commit()
    return q


@router.delete("/projects/{project_id}/questions/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_question(question_id: uuid.UUID, access: Owner, db: DB) -> None:
    q = _get_question(db, access.project.id, question_id)
    audit.record(db, "question.delete", "question", q.id, user_id=access.user.id, project_id=access.project.id, text=q.text[:200])
    db.delete(q)
    db.commit()


# ---------------------------------------------------------------------------------------------- relations


@router.get("/projects/{project_id}/question-relations", response_model=list[RelationOut])
def list_relations(access: Viewer, db: DB) -> list[QuestionRelation]:
    return list(
        db.scalars(
            select(QuestionRelation)
            .join(Question, Question.id == QuestionRelation.source_question_id)
            .where(Question.project_id == access.project.id)
        )
    )


@router.post("/projects/{project_id}/question-relations", response_model=RelationOut, status_code=status.HTTP_201_CREATED)
def create_relation(body: RelationCreate, access: Annotator, db: DB) -> QuestionRelation:
    if body.source_question_id == body.target_question_id:
        raise ValidationFailed("A question cannot be related to itself")
    _get_question(db, access.project.id, body.source_question_id)
    _get_question(db, access.project.id, body.target_question_id)
    existing = db.scalar(
        select(QuestionRelation).where(
            or_(
                (QuestionRelation.source_question_id == body.source_question_id) & (QuestionRelation.target_question_id == body.target_question_id),
                (QuestionRelation.source_question_id == body.target_question_id) & (QuestionRelation.target_question_id == body.source_question_id),
            )
        )
    )
    if existing:
        raise ConflictError("These questions are already related", details={"relation_id": str(existing.id)})
    rel = QuestionRelation(**body.model_dump())
    db.add(rel)
    db.flush()
    audit.record(db, "relation.create", "question_relation", rel.id, user_id=access.user.id, project_id=access.project.id, type=body.relation_type.value)
    db.commit()
    return rel


@router.delete("/projects/{project_id}/question-relations/{relation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_relation(relation_id: uuid.UUID, access: Annotator, db: DB) -> None:
    rel = db.get(QuestionRelation, relation_id)
    if rel is None:
        raise NotFoundError("Relation not found")
    _get_question(db, access.project.id, rel.source_question_id)
    db.delete(rel)
    db.commit()


@router.get("/projects/{project_id}/question-groups", response_model=list[QuestionGroup])
def question_groups(access: Viewer, db: DB) -> list[QuestionGroup]:
    """Connected components over TRANSLATION and INSPIRED relations (INDEPENDENT links do not group)."""
    rels = list_relations(access, db)
    parent: dict[uuid.UUID, uuid.UUID] = {}

    def find(x: uuid.UUID) -> uuid.UUID:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    types: dict[uuid.UUID, set] = defaultdict(set)
    for r in rels:
        if r.relation_type == QuestionRelationType.INDEPENDENT:
            continue
        a, b = find(r.source_question_id), find(r.target_question_id)
        parent[a] = b
    for r in rels:
        if r.relation_type != QuestionRelationType.INDEPENDENT:
            types[find(r.source_question_id)].add(r.relation_type)
    groups: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for q in list(parent):
        groups[find(q)].append(q)
    langs = dict(db.execute(select(Question.id, Question.language).where(Question.project_id == access.project.id)).all())
    return [
        QuestionGroup(question_ids=sorted(members, key=str), languages=sorted({langs.get(m, "?") for m in members}), relation_types=sorted(types[root]))
        for root, members in groups.items()
        if len(members) > 1
    ]


# ------------------------------------------------------------------------------------------------ answers


def _get_answer(db, project_id: uuid.UUID, answer_id: uuid.UUID) -> Answer:
    row = db.execute(select(Answer, Question.project_id).join(Question).where(Answer.id == answer_id)).first()
    if row is None or row[1] != project_id:
        raise NotFoundError("Answer not found")
    return row[0]


@router.get("/projects/{project_id}/answers", response_model=Page[AnswerListItem])
def list_answers(
    access: Viewer,
    db: DB,
    question_id: uuid.UUID | None = None,
    language: str | None = None,
    source_type: SourceType | None = None,
    source_model: str | None = None,
    search: str | None = Query(default=None, max_length=200),
    duplicates: bool | None = None,
    import_id: str | None = Query(default=None, description="Dataset (import) id, or 'manual' for hand-entered answers"),
    label: str | None = Query(default=None, description="OK | BAD | UNSURE | unannotated | conflict"),
    page: int = 1,
    page_size: int = 50,
) -> Page[AnswerListItem]:
    offset, limit = paginate(page, page_size)
    query = select(Answer).join(Question).where(Question.project_id == access.project.id)
    if question_id:
        query = query.where(Answer.question_id == question_id)
    if language:
        query = query.where(Answer.language == language)
    if source_type:
        query = query.where(Answer.source_type == source_type)
    if source_model:
        query = query.where(Answer.source_model == source_model)
    if search:
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.where(Answer.text.ilike(f"%{escaped}%", escape="\\"))
    if import_id == "manual":
        query = query.where(Answer.import_id.is_(None))
    elif import_id:
        try:
            query = query.where(Answer.import_id == uuid.UUID(import_id))
        except ValueError as exc:
            raise ValidationFailed("import_id must be a UUID or 'manual'") from exc
    if duplicates is not None:
        query = query.where(Answer.is_duplicate.is_(duplicates))
    if label:
        annotated = select(Annotation.answer_id)
        if label == "unannotated":
            query = query.where(Answer.id.not_in(annotated))
        elif label in ("OK", "BAD", "UNSURE"):
            query = query.where(Answer.id.in_(annotated.where(Annotation.label == label)))
        elif label != "conflict":
            raise ValidationFailed("Unknown label filter")
    if label == "conflict":
        ids = list(db.scalars(query.with_only_columns(Answer.id)))
        conflicts = [a for a, c in consensus_for_answers(db, ids).items() if c.status == "conflict"]
        query = select(Answer).where(Answer.id.in_(conflicts))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    answers = list(db.scalars(query.order_by(Answer.created_at, Answer.id).offset(offset).limit(limit)))
    cons = consensus_for_answers(db, [a.id for a in answers])
    mine = dict(
        db.execute(select(Annotation.answer_id, Annotation.label).where(Annotation.annotator_id == access.user.id, Annotation.answer_id.in_([a.id for a in answers]))).all()
    )
    preds: dict = {}
    for qid in {a.question_id for a in answers}:
        run = latest_run(db, qid)
        if run:
            for r in db.scalars(
                select(EvaluationResult).where(EvaluationResult.evaluation_run_id == run.id, EvaluationResult.answer_id.in_([a.id for a in answers]))
            ):
                preds[r.answer_id] = r
    items = []
    for a in answers:
        c, p = cons[a.id], preds.get(a.id)
        items.append(
            AnswerListItem(
                **AnswerOut.model_validate(a).model_dump(),
                consensus_label=c.label.value if c.label else None,
                consensus_status=c.status,
                my_label=mine[a.id].value if a.id in mine else None,
                predicted_label=p.predicted_label.value if p and p.predicted_label else None,
                confidence=p.confidence if p else None,
                validation_status=p.validation_status.value if p else None,
            )
        )
    return Page(items=items, total=total, page=page, page_size=limit)


@router.post("/projects/{project_id}/questions/{question_id}/answers", response_model=list[AnswerOut], status_code=status.HTTP_201_CREATED)
def create_answers(question_id: uuid.UUID, body: AnswersCreate, access: Annotator, db: DB) -> list[Answer]:
    q = _get_question(db, access.project.id, question_id)
    existing = set(db.scalars(select(Answer.text_hash).where(Answer.question_id == q.id)))
    created = []
    for item in body.answers:
        digest = text_hash(item.text)
        a = Answer(
            id=uuid.uuid4(),
            question_id=q.id,
            text=item.text.strip(),
            text_hash=digest,
            language=item.language or q.language,
            source_type=item.source_type,
            source_model=item.source_model,
            external_id=item.external_id,
            is_duplicate=digest in existing,
            meta=item.metadata,
        )
        existing.add(digest)
        db.add(a)
        created.append(a)
    db.flush()
    labelled: dict[str, list[uuid.UUID]] = {}
    for item, a in zip(body.answers, created, strict=True):
        if item.label:
            labelled.setdefault(item.label, []).append(a.id)
    for label, ids in labelled.items():
        apply_annotations(db, access.project.id, access.user.id, ids, AnnotationLabel(label), "Entered with the answer")
    audit.record(db, "answer.create", "question", q.id, user_id=access.user.id, project_id=access.project.id, count=len(created))
    db.commit()
    return created


@router.get("/projects/{project_id}/answers/{answer_id}", response_model=AnswerOut)
def get_answer(answer_id: uuid.UUID, access: Viewer, db: DB) -> Answer:
    return _get_answer(db, access.project.id, answer_id)


@router.patch("/projects/{project_id}/answers/{answer_id}", response_model=AnswerOut)
def update_answer(answer_id: uuid.UUID, body: AnswerUpdate, access: Annotator, db: DB) -> Answer:
    a = _get_answer(db, access.project.id, answer_id)
    data = body.model_dump(exclude_unset=True)
    if "text" in data:
        data["text"] = data["text"].strip()
        a.text_hash = text_hash(data["text"])
    for key, value in data.items():
        setattr(a, key, value)
    audit.record(db, "answer.update", "answer", a.id, user_id=access.user.id, project_id=access.project.id, fields=list(data))
    db.commit()
    return a


@router.delete("/projects/{project_id}/answers/{answer_id}", response_model=Message)
def delete_answer(answer_id: uuid.UUID, access: Owner, db: DB) -> Message:
    a = _get_answer(db, access.project.id, answer_id)
    audit.record(db, "answer.delete", "answer", a.id, user_id=access.user.id, project_id=access.project.id)
    db.delete(a)
    db.commit()
    return Message(message="Answer deleted")


# -------------------------------------------------------------------------------------------- statistics


@router.get("/projects/{project_id}/stats/dataset", response_model=DatasetStats)
def dataset_stats(access: Viewer, db: DB) -> DatasetStats:
    base = select(Answer).join(Question).where(Question.project_id == access.project.id).subquery()

    def grouped(column) -> dict[str, int]:
        return {str(k) if k is not None else "unknown": v for k, v in db.execute(select(column, func.count()).group_by(column)).all()}

    lengths = db.execute(
        select(func.avg(func.length(base.c.text)), func.min(func.length(base.c.text)), func.max(func.length(base.c.text)))
    ).one()
    per_question = [
        {"question_id": qid, "text": text, "language": lang, "answers": n, "duplicates": d}
        for qid, text, lang, n, d in db.execute(
            select(Question.id, Question.text, Question.language, func.count(Answer.id), func.count(Answer.id).filter(Answer.is_duplicate))
            .outerjoin(Answer, Answer.question_id == Question.id)
            .where(Question.project_id == access.project.id)
            .group_by(Question.id)
            .order_by(Question.created_at)
        )
    ]
    return DatasetStats(
        questions=len(per_question),
        answers=db.scalar(select(func.count()).select_from(base)) or 0,
        duplicates=db.scalar(select(func.count()).select_from(base).where(base.c.is_duplicate)) or 0,
        by_language=grouped(base.c.language),
        by_source=grouped(base.c.source_type),
        by_model={k: v for k, v in grouped(base.c.source_model).items() if k != "unknown"},
        answer_length={
            "mean": round(float(lengths[0]), 1) if lengths[0] is not None else None,
            "min": lengths[1],
            "max": lengths[2],
        },
        per_question=per_question,
    )
