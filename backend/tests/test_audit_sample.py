"""Random audit sample: unbiased accuracy estimate with a Wilson interval."""

import json

import pytest

from app.services.evaluation.metrics import wilson_interval
from tests.conftest import SMALL_DATASET


def test_wilson_interval_known_values():
    lo, hi = wilson_interval(8, 10)
    assert lo == pytest.approx(0.4902, abs=1e-3) and hi == pytest.approx(0.9433, abs=1e-3)
    lo, hi = wilson_interval(10, 10)  # all correct still leaves real uncertainty
    assert hi == 1.0 and lo == pytest.approx(0.7225, abs=1e-3)
    assert wilson_interval(0, 0) is None


def test_audit_sample_flow(make_user):
    owner = make_user("owner")
    pid = owner.post("/api/v1/projects", json={"name": "Audit"}).json()["id"]
    owner.post(f"/api/v1/projects/{pid}/imports", files={"file": ("d.json", json.dumps(SMALL_DATASET).encode(), "application/json")})
    qid = next(q["id"] for q in owner.get(f"/api/v1/projects/{pid}/questions").json() if q["external_id"] == "q1")
    answers = {a["external_id"]: a["id"] for a in owner.get(f"/api/v1/projects/{pid}/answers", params={"question_id": qid, "page_size": 100}).json()["items"]}

    # label a homogeneous chunk first (what an annotator does with clusters)
    owner.post(f"/api/v1/projects/{pid}/annotations", json={"answer_ids": [answers[f"ok{i}"] for i in range(4)], "label": "OK"})
    owner.post(f"/api/v1/projects/{pid}/annotations", json={"answer_ids": [answers[f"bad{i}"] for i in range(3)], "label": "BAD"})

    assert owner.post(f"/api/v1/projects/{pid}/questions/{qid}/audit-samples", json={"size": 500}).status_code == 422
    r = owner.post(f"/api/v1/projects/{pid}/questions/{qid}/audit-samples", json={"size": 6, "seed": 3})
    assert r.status_code == 201, r.text
    sample = r.json()
    assert sample["sample"]["size"] == 6 and sample["sample"]["population"] == 9  # 16 answers - 7 labelled
    drawn = {i["answer_id"] for i in sample["items"]}
    assert not drawn & {answers[f"ok{i}"] for i in range(4)}, "audit samples only unlabelled answers"
    # same seed -> same sample
    again = owner.post(f"/api/v1/projects/{pid}/questions/{qid}/audit-samples", json={"size": 6, "seed": 3}).json()
    assert {i["answer_id"] for i in again["items"]} == drawn

    truth = {v: ("OK" if k.startswith("ok") or k == "dup1" else "BAD") for k, v in answers.items()}
    for aid in drawn:
        owner.post(f"/api/v1/projects/{pid}/annotations", json={"answer_ids": [aid], "label": truth[aid]})
    params = {"k": 3, "min_examples": 2, "similarity_threshold": 0.1, "confidence_threshold": 0.5}
    job = owner.post(f"/api/v1/projects/{pid}/evaluations", json={"question_id": qid, "parameters": params}).json()
    assert job["status"] == "completed", job["error_message"]
    latest = owner.get(f"/api/v1/projects/{pid}/questions/{qid}/audit-samples/latest").json()
    assert latest["labelled"] == 6
    report = latest["report"]
    assert report["evaluated"] == 6 and report["labelled"] == 6
    assert report["accuracy_all_ci95"] is not None and report["accuracy_all_ci95"][0] <= (report["accuracy_all"] or 0) <= report["accuracy_all_ci95"][1]
    overview = owner.get(f"/api/v1/projects/{pid}/stats/overview").json()
    q_row = next(r for r in overview["holdout"]["by_question"] if r["question_id"] == qid)
    assert q_row["audit"]["sample_size"] == 6
