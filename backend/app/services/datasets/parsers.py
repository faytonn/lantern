"""Parsing of JSON, CSV and HTML datasets into a common record structure, with configurable field mapping.

Formats:
- JSON, nested:  {"dataset_name": "...", "questions": [{"id", "title", "text", "language", "reference_answer",
                  "answers": [{"id", "text", "source", "model", "language", "label" | "mark"}]}],
                  "relations": [{"source": "q1", "target": "q2", "type": "TRANSLATION"}]}
                 Question text may be HTML (images, video). Answer "label"/"mark" (OK, BAD, UNSURE, correct, ...)
                 imports an existing human judgement.
- JSON, flat:    a list of row objects (or {"rows": [...]}) read with the field mapping, like CSV.
- CSV / TSV:     one answer per row; the field mapping says which column holds what.
- HTML:          either a <table> (read like CSV) or sections marked with class="question" / data-question-id,
                 holding the question text in an element with class "question-text" (or the first heading) and
                 answers in elements with class "answer" (or <li>). Answer attributes come from data-* attributes.
"""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field
from typing import Any

FIELDS = (
    "question_title",
    "question_id",
    "question_text",
    "question_language",
    "reference_answer",
    "answer_id",
    "answer_text",
    "answer_language",
    "source",
    "model",
    "label",
)

# Column names recognised automatically (lower-cased) when no explicit mapping is given.
SYNONYMS: dict[str, tuple[str, ...]] = {
    "question_id": ("question_id", "qid", "question id", "question_external_id"),
    "question_text": ("question_text", "question", "prompt", "question text"),
    "question_language": ("question_language", "question_lang"),
    "reference_answer": ("reference_answer", "reference", "gold_answer"),
    "answer_id": ("answer_id", "aid", "answer id", "id"),
    "answer_text": ("answer_text", "answer", "response", "text", "answer text"),
    "answer_language": ("answer_language", "language", "lang", "answer_lang"),
    "source": ("source", "source_type", "author_type", "origin"),
    "model": ("model", "source_model", "llm", "llm_model"),
    "question_title": ("question_title", "title"),
    "label": ("label", "mark", "gold_label", "annotation"),
}


class ParseError(ValueError):
    pass


@dataclass
class AnswerRecord:
    text: str
    external_id: str | None = None
    language: str | None = None
    source: str | None = None
    model: str | None = None
    label: str | None = None  # OK / BAD / UNSURE that came with the dataset
    metadata: dict[str, Any] = field(default_factory=dict)
    row: int | None = None


@dataclass
class QuestionRecord:
    text: str
    title: str | None = None
    external_id: str | None = None
    language: str | None = None
    reference_answer: str | None = None
    answers: list[AnswerRecord] = field(default_factory=list)


@dataclass
class RelationRecord:
    source: str
    target: str
    relation_type: str


@dataclass
class ParsedDataset:
    file_format: str
    questions: list[QuestionRecord]
    relations: list[RelationRecord] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)
    mapping: dict[str, str] = field(default_factory=dict)
    dataset_name: str | None = None

    @property
    def answer_count(self) -> int:
        return sum(len(q.answers) for q in self.questions)


def detect_format(filename: str, content: bytes) -> str:
    name = filename.lower()
    for ext, fmt in ((".json", "json"), (".csv", "csv"), (".tsv", "csv"), (".html", "html"), (".htm", "html")):
        if name.endswith(ext):
            return fmt
    head = content[:512].lstrip().lower()
    if head.startswith((b"{", b"[")):
        return "json"
    if head.startswith((b"<!doctype", b"<html", b"<table", b"<section", b"<div")):
        return "html"
    return "csv"


def suggest_mapping(columns: list[str]) -> dict[str, str]:
    lower = {c.lower().strip(): c for c in columns}
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for target, names in SYNONYMS.items():
        for name in names:
            if name in lower and lower[name] not in used:
                mapping[target] = lower[name]
                used.add(lower[name])
                break
    return mapping


_LABELS = {
    "ok": "OK", "correct": "OK", "true": "OK", "yes": "OK", "1": "OK", "good": "OK",
    "bad": "BAD", "incorrect": "BAD", "wrong": "BAD", "false": "BAD", "no": "BAD", "0": "BAD",
    "unsure": "UNSURE", "uncertain": "UNSURE", "?": "UNSURE",
}


def normalise_label(value: Any) -> str | None:
    """Map label spellings found in datasets onto OK / BAD / UNSURE; anything else means unlabelled."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "OK" if value else "BAD"
    return _LABELS.get(str(value).strip().lower())


def looks_like_html(text: str) -> bool:
    return bool(re.search(r"<(p|div|img|video|audio|br|b|i|em|strong|ul|ol|li|a|span|table|figure|h[1-6]|code|pre)[\s>/]", text, re.I))


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _rows_to_questions(rows: list[dict[str, Any]], mapping: dict[str, str], errors: list) -> list[QuestionRecord]:
    if "answer_text" not in mapping:
        raise ParseError("The field mapping must say which column holds the answer text (answer_text)")
    if "question_text" not in mapping and "question_id" not in mapping:
        raise ParseError("The field mapping needs a question_text or question_id column")
    mapped_columns = set(mapping.values())
    questions: dict[str, QuestionRecord] = {}
    for index, row in enumerate(rows, start=1):

        def get(key: str, row: dict[str, Any] = row) -> str | None:
            return _clean(row.get(mapping[key])) if key in mapping else None

        q_text = get("question_text")
        q_id = get("question_id")
        key = q_id or q_text
        if not key:
            errors.append({"row": index, "message": "Row has no question text or question id"})
            continue
        if key not in questions:
            questions[key] = QuestionRecord(
                text=q_text or q_id or "",
                external_id=q_id,
                language=get("question_language"),
                reference_answer=get("reference_answer"),
                title=get("question_title"),
            )
        elif q_text and not questions[key].text:
            questions[key].text = q_text
        metadata = {k: v for k, v in row.items() if k not in mapped_columns and _clean(v) is not None}
        questions[key].answers.append(
            AnswerRecord(
                text=get("answer_text") or "",
                external_id=get("answer_id"),
                language=get("answer_language"),
                source=get("source"),
                model=get("model"),
                label=normalise_label(get("label")),
                metadata=metadata,
                row=index,
            )
        )
    return list(questions.values())


def _parse_json(content: bytes, mapping: dict[str, str] | None) -> ParsedDataset:
    try:
        data = json.loads(content.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ParseError(f"Invalid JSON: {exc}") from exc
    errors: list = []
    if isinstance(data, dict) and isinstance(data.get("questions"), list):
        questions = []
        for qi, q in enumerate(data["questions"], start=1):
            if not isinstance(q, dict) or not _clean(q.get("text")):
                errors.append({"row": qi, "message": "Question without text skipped"})
                continue
            record = QuestionRecord(
                text=_clean(q.get("text")) or "",
                external_id=_clean(q.get("id")),
                language=_clean(q.get("language")),
                reference_answer=_clean(q.get("reference_answer")),
                title=_clean(q.get("title")),
            )
            for ai, a in enumerate(q.get("answers") or [], start=1):
                if isinstance(a, str):
                    a = {"text": a}
                if not isinstance(a, dict):
                    errors.append({"row": f"{qi}.{ai}", "message": "Answer is not an object"})
                    continue
                known = {"id", "text", "language", "source", "model", "label", "mark"}
                record.answers.append(
                    AnswerRecord(
                        text=_clean(a.get("text")) or "",
                        external_id=_clean(a.get("id")),
                        language=_clean(a.get("language")),
                        source=_clean(a.get("source")),
                        model=_clean(a.get("model")),
                        label=normalise_label(a.get("label") or a.get("mark")),
                        metadata={k: v for k, v in a.items() if k not in known},
                        row=ai,
                    )
                )
            for key, label, role in (("reference_answers", "OK", "reference"), ("anti_answers", "BAD", "anti_reference"), ("antianswers", "BAD", "anti_reference")):
                for text in q.get(key) or []:
                    if _clean(text if isinstance(text, str) else text.get("text") if isinstance(text, dict) else None):
                        record.answers.append(
                            AnswerRecord(text=_clean(text if isinstance(text, str) else text["text"]) or "", source="reference", label=label, metadata={"role": role})
                        )
            questions.append(record)
        relations = [
            RelationRecord(str(r.get("source")), str(r.get("target")), str(r.get("type", "")).upper())
            for r in data.get("relations") or []
            if isinstance(r, dict)
        ]
        return ParsedDataset("json", questions, relations, errors=errors, dataset_name=_clean(data.get("dataset_name")))

    rows = data.get("rows") if isinstance(data, dict) else data
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ParseError('JSON must be {"questions": [...]} or a list of row objects')
    columns = list(dict.fromkeys(k for r in rows for k in r))
    mapping = mapping or suggest_mapping(columns)
    return ParsedDataset("json", _rows_to_questions(rows, mapping, errors), columns=columns, errors=errors, mapping=mapping)


def _parse_csv(content: bytes, mapping: dict[str, str] | None) -> ParsedDataset:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames:
        raise ParseError("CSV has no header row")
    rows = list(reader)
    columns = [c for c in reader.fieldnames if c]
    mapping = mapping or suggest_mapping(columns)
    errors: list = []
    return ParsedDataset("csv", _rows_to_questions(rows, mapping, errors), columns=columns, errors=errors, mapping=mapping)


def _parse_html(content: bytes, mapping: dict[str, str] | None) -> ParsedDataset:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(content, "html.parser")
    sections = soup.select("[data-question-id], .question")
    errors: list = []
    if sections:
        questions = []
        for qi, section in enumerate(sections, start=1):
            text_el = section.select_one(".question-text") or section.find(["h1", "h2", "h3", "h4"])
            q_text = _clean(text_el.get_text(" ", strip=True) if text_el else None)
            if not q_text:
                errors.append({"row": qi, "message": "Question section without text skipped"})
                continue
            record = QuestionRecord(
                text=q_text,
                external_id=_clean(section.get("data-question-id")),
                language=_clean(section.get("data-language") or section.get("lang")),
            )
            answer_els = section.select(".answer") or section.find_all("li")
            for ai, el in enumerate(answer_els, start=1):
                record.answers.append(
                    AnswerRecord(
                        text=_clean(el.get_text(" ", strip=True)) or "",
                        external_id=_clean(el.get("data-answer-id") or el.get("id")),
                        language=_clean(el.get("data-language") or el.get("lang")),
                        source=_clean(el.get("data-source")),
                        model=_clean(el.get("data-model")),
                        row=ai,
                    )
                )
            questions.append(record)
        return ParsedDataset("html", questions, errors=errors)

    table = soup.find("table")
    if table is None:
        raise ParseError("HTML must contain a <table> or elements with class 'question' / data-question-id")
    header_cells = table.find("tr").find_all(["th", "td"])
    columns = [c.get_text(" ", strip=True) for c in header_cells]
    rows = []
    for tr in table.find_all("tr")[1:]:
        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
        if cells:
            rows.append(dict(zip(columns, cells, strict=False)))
    mapping = mapping or suggest_mapping(columns)
    return ParsedDataset("html", _rows_to_questions(rows, mapping, errors), columns=columns, errors=errors, mapping=mapping)


def parse_dataset(filename: str, content: bytes, mapping: dict[str, str] | None = None, file_format: str | None = None) -> ParsedDataset:
    if mapping:
        unknown = set(mapping) - set(FIELDS)
        if unknown:
            raise ParseError(f"Unknown mapping fields: {', '.join(sorted(unknown))}")
        mapping = {k: v for k, v in mapping.items() if v}
    fmt = file_format or detect_format(filename, content)
    parser = {"json": _parse_json, "csv": _parse_csv, "html": _parse_html}.get(fmt)
    if parser is None:
        raise ParseError(f"Unsupported format '{fmt}'")
    return parser(content, mapping)
