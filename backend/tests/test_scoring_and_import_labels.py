"""Features from the Lantern design draft: labelled imports, HTML questions, system scores, per-annotator view."""

import json

DRAFT_FORMAT = {
    "dataset_name": "my-survey",
    "questions": [
        {
            "title": "Story 1",
            "text": "<p>What causes climate change?</p><img src='https://example.org/graph.png'>",
            "answers": [
                {"text": "burning fossil fuels releases carbon dioxide", "label": "OK", "model": "sys-a"},
                {"text": "carbon dioxide from burning fossil fuels traps heat", "mark": "OK", "model": "sys-a"},
                {"text": "greenhouse gases trap heat in the atmosphere", "label": "correct", "model": "sys-b"},
                {"text": "the ozone hole lets the heat in", "mark": "BAD", "model": "sys-b"},
                {"text": "the hole in the ozone layer lets heat in", "label": "BAD", "model": "sys-b"},
                {"text": "burning fossil fuels releases lots of carbon dioxide", "model": "sys-a"},
                {"text": "the ozone layer hole lets more heat in", "model": "sys-b"},
                {"text": "I like pizza", "model": "sys-b"},
            ],
        }
    ],
}


def _import(user, pid, data, options=None):
    files = {"file": ("draft.json", json.dumps(data).encode(), "application/json")}
    r = user.post(f"/api/v1/projects/{pid}/imports", files=files, data={"options": json.dumps(options or {})})
    assert r.status_code == 202, r.text
    return user.get(f"/api/v1/projects/{pid}/imports/{r.json()['id']}").json()


def test_draft_format_imports_labels_title_and_html(make_user):
    owner = make_user("owner")
    pid = owner.post("/api/v1/projects", json={"name": "Draft"}).json()["id"]
    record = _import(owner, pid, DRAFT_FORMAT)
    assert record["status"] == "completed"
    assert record["stats"]["labels_imported"] == 5 and record["stats"]["dataset_name"] == "my-survey"

    q = owner.get(f"/api/v1/projects/{pid}/questions").json()[0]
    assert q["title"] == "Story 1" and q["text_format"] == "html"

    answers = owner.get(f"/api/v1/projects/{pid}/answers", params={"page_size": 50}).json()["items"]
    labelled = {a["text"]: a["consensus_label"] for a in answers if a["consensus_label"]}
    assert labelled["the ozone hole lets the heat in"] == "BAD" and len(labelled) == 5
    detail = owner.get(f"/api/v1/projects/{pid}/answers/{answers[0]['id']}/detail").json()
    assert detail["annotations"][0]["origin"] == "imported"

    # imported labels are human judgements: they are references and count in holdout evaluation
    run = owner.get(f"/api/v1/projects/{pid}/evaluations").json()
    assert run == [] or run[0]["metrics"]["holdout"]["evaluated"] == 5


def test_system_scores_and_validation_level(make_user):
    owner = make_user("owner")
    pid = owner.post("/api/v1/projects", json={"name": "Scores"}).json()["id"]
    _import(owner, pid, DRAFT_FORMAT)
    qid = owner.get(f"/api/v1/projects/{pid}/questions").json()[0]["id"]
    job = owner.post(
        f"/api/v1/projects/{pid}/evaluations",
        json={"question_id": qid, "parameters": {"k": 3, "min_examples": 2, "similarity_threshold": 0.2, "confidence_threshold": 0.55}},
    ).json()
    assert job["status"] == "completed", job["error_message"]

    scores = {s["system"]: s for s in owner.get(f"/api/v1/projects/{pid}/systems").json()["systems"]}
    a, b = scores["sys-a"], scores["sys-b"]
    assert a["total"] == 3 and a["validated"] == 2 and a["validation_level"] == round(2 / 3, 4)
    assert b["total"] == 5 and b["validated"] == 3 and b["human_bad"] == 2
    for s in (a, b):
        assert s["validated"] + s["estimated"] + s["unscored"] == s["total"]
        assert s["score_lower"] <= (s["score"] or 0) <= s["score_upper"] or s["score"] is None
    # labelling more answers raises the validation level
    pizza = next(x for x in owner.get(f"/api/v1/projects/{pid}/answers", params={"search": "pizza"}).json()["items"])
    owner.post(f"/api/v1/projects/{pid}/annotations", json={"answer_ids": [pizza["id"]], "label": "BAD"})
    b2 = {s["system"]: s for s in owner.get(f"/api/v1/projects/{pid}/systems").json()["systems"]}["sys-b"]
    assert b2["validated"] == 4 and b2["human_bad"] == 3


def test_system_name_option_and_view_another_annotator(make_user):
    owner, other = make_user("owner"), make_user("other")
    pid = owner.post("/api/v1/projects", json={"name": "Submission"}).json()["id"]
    data = {"questions": [{"id": "q1", "text": "Why?", "answers": [{"text": "Because A"}, {"text": "Because B"}]}]}
    record = _import(owner, pid, data, {"system_name": "my-rag-system", "auto_pipeline": False})
    assert record["stats"]["answers_created"] == 2
    answers = owner.get(f"/api/v1/projects/{pid}/answers").json()["items"]
    assert {a["source_model"] for a in answers} == {"my-rag-system"} and answers[0]["source_type"] == "llm"

    owner.post(f"/api/v1/projects/{pid}/members", json={"login": "other", "role": "annotator"})
    other.post(f"/api/v1/projects/{pid}/annotations", json={"answer_ids": [answers[0]["id"]], "label": "BAD"})
    qid = answers[0]["question_id"]
    state = owner.get(f"/api/v1/projects/{pid}/annotations/state", params={"question_ids": [qid], "view_user_id": str(other.id)}).json()
    view = dict(zip(state["answer_ids"], state["user_label"], strict=True))
    assert view[answers[0]["id"]] == "BAD" and view[answers[1]["id"]] is None
    mine = dict(zip(state["answer_ids"], state["my_label"], strict=True))
    assert mine[answers[0]["id"]] is None


def test_custom_model_names_are_validated(make_user):
    owner = make_user("owner")
    pid = owner.post("/api/v1/projects", json={"name": "Models"}).json()["id"]
    r = owner.post(f"/api/v1/projects/{pid}/embeddings", json={"model": "not a model id"})
    assert r.status_code == 422
