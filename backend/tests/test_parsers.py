import json

import pytest

from app.services.datasets.parsers import ParseError, detect_format, parse_dataset, suggest_mapping
from tests.conftest import SMALL_DATASET


def test_nested_json_with_relations():
    parsed = parse_dataset("d.json", json.dumps(SMALL_DATASET).encode())
    assert parsed.file_format == "json"
    assert len(parsed.questions) == 2 and parsed.answer_count == 18
    assert parsed.relations[0].relation_type == "TRANSLATION"
    llm = [a for a in parsed.questions[0].answers if a.source == "llm"]
    assert llm[0].model == "demo-llm-alpha"


def test_csv_with_suggested_and_explicit_mapping():
    csv = "qid;prompt;response;lang;author\nq1;Why?;Because;en;human\nq1;Why?;No idea;en;llm\nq2;How?;Like this;de;human\n"
    parsed = parse_dataset("d.csv", csv.encode())
    assert parsed.mapping["answer_text"] == "response" and parsed.mapping["question_id"] == "qid"
    assert [len(q.answers) for q in parsed.questions] == [2, 1]
    explicit = parse_dataset("d.csv", csv.encode(), {"question_text": "prompt", "answer_text": "lang"})
    assert explicit.questions[0].answers[0].text == "en"
    assert explicit.questions[0].answers[0].metadata["author"] == "human"


def test_csv_without_answer_column_fails():
    with pytest.raises(ParseError):
        parse_dataset("d.csv", b"a,b\n1,2\n")


def test_html_sections_and_tables():
    html = b"""<section class="question" data-question-id="q9" lang="en"><h2>What is DNS?</h2>
      <ul><li data-source="llm" data-model="m1">It maps names to IP addresses</li><li>a phone book</li></ul></section>"""
    parsed = parse_dataset("page.html", html)
    assert parsed.questions[0].external_id == "q9" and parsed.answer_count == 2
    assert parsed.questions[0].answers[0].model == "m1"
    table = b"<table><tr><th>question</th><th>answer</th></tr><tr><td>Q?</td><td>A1</td></tr><tr><td>Q?</td><td>A2</td></tr></table>"
    assert parse_dataset("t.html", table).answer_count == 2


def test_detect_format_and_mapping_suggestions():
    assert detect_format("x.unknown", b'{"a":1}') == "json"
    assert detect_format("x", b"<table>") == "html"
    assert suggest_mapping(["Question", "Answer", "Language"]) == {"question_text": "Question", "answer_text": "Answer", "answer_language": "Language"}


def test_invalid_json_raises():
    with pytest.raises(ParseError):
        parse_dataset("x.json", b"{not json")
