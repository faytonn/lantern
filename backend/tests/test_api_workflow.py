"""End-to-end: import -> embeddings -> projection + clustering -> annotate -> predictions -> review -> export."""

import json

import pytest

from tests.conftest import SMALL_DATASET


@pytest.fixture
def project(make_user):
    owner = make_user("owner")
    pid = owner.post("/api/v1/projects", json={"name": "Climate"}).json()["id"]
    files = {"file": ("small.json", json.dumps(SMALL_DATASET).encode(), "application/json")}
    r = owner.post(f"/api/v1/projects/{pid}/imports", files=files, data={"options": json.dumps({"duplicate_strategy": "mark"})})
    assert r.status_code == 202, r.text
    record = owner.get(f"/api/v1/projects/{pid}/imports/{r.json()['id']}").json()
    assert record["status"] == "completed", record
    assert record["stats"]["answers_created"] == 18 and record["stats"]["duplicates_found"] == 1
    questions = {q["external_id"]: q for q in owner.get(f"/api/v1/projects/{pid}/questions").json()}
    return owner, pid, questions


def _answers(user, pid, qid):
    items = user.get(f"/api/v1/projects/{pid}/answers", params={"question_id": qid, "page_size": 100}).json()["items"]
    return {a["external_id"]: a for a in items}


def test_import_pipeline_creates_embeddings_and_projections(project):
    owner, pid, questions = project
    jobs = owner.get(f"/api/v1/projects/{pid}/jobs").json()
    assert {j["job_type"] for j in jobs} >= {"import", "embedding", "projection"}
    assert all(j["status"] == "completed" for j in jobs), [(j["job_type"], j["error_message"]) for j in jobs]
    coverage = owner.get(f"/api/v1/projects/{pid}/embeddings").json()
    assert coverage[0]["embedded"] == 18 and coverage[0]["dimensions"] == 384

    projections = owner.get(f"/api/v1/projects/{pid}/projections", params={"question_id": questions["q1"]["id"]}).json()
    assert len(projections) == 1 and projections[0]["algorithm"] == "umap"
    ps = projections[0]
    assert ps["clustering"]["algorithm"] == "hdbscan" and "trustworthiness" in ps["quality"]
    points = owner.get(f"/api/v1/projects/{pid}/projections/{ps['id']}/points").json()
    assert len(points["answer_ids"]) == 16 and len(points["x"]) == 16
    assert max(abs(v) for v in points["x"] + points["y"]) <= 1.0001

    # Re-running embeddings skips unchanged answers.
    job = owner.post(f"/api/v1/projects/{pid}/embeddings", json={"then_project": False}).json()
    assert job["result"]["generated"] == 0 and job["result"]["skipped"] == 18

    groups = owner.get(f"/api/v1/projects/{pid}/question-groups").json()
    assert len(groups) == 1 and set(groups[0]["languages"]) == {"en", "cs"}


def test_annotation_undo_predictions_and_stable_projection(project):
    owner, pid, questions = project
    qid = questions["q1"]["id"]
    ans = _answers(owner, pid, qid)
    ps = owner.get(f"/api/v1/projects/{pid}/projections", params={"question_id": qid}).json()[0]
    before = owner.get(f"/api/v1/projects/{pid}/projections/{ps['id']}/points").json()

    ok_ids = [ans[f"ok{i}"]["id"] for i in range(5)]
    bad_ids = [ans[f"bad{i}"]["id"] for i in range(3)]
    r = owner.post(f"/api/v1/projects/{pid}/annotations", json={"answer_ids": ok_ids, "label": "OK", "comment": "fossil fuels"})
    assert r.json()["changed"] == 5 and r.json()["evaluation_job_ids"]
    owner.post(f"/api/v1/projects/{pid}/annotations", json={"answer_ids": bad_ids, "label": "BAD"})

    # Labels never move points.
    after = owner.get(f"/api/v1/projects/{pid}/projections/{ps['id']}/points").json()
    assert before["x"] == after["x"] and before["y"] == after["y"]

    state = owner.get(f"/api/v1/projects/{pid}/annotations/state", params={"question_ids": [qid]}).json()
    labels = dict(zip(state["answer_ids"], state["consensus_label"], strict=True))
    assert labels[ok_ids[0]] == "OK" and labels[bad_ids[0]] == "BAD"

    run = owner.get(f"/api/v1/projects/{pid}/evaluations", params={"question_id": qid}).json()[0]
    assert run["status"] == "completed" and run["trigger"] == "annotation"
    assert run["metrics"]["references"] == 8 and run["metrics"]["holdout"]["evaluated"] == 8

    preds = owner.get(f"/api/v1/projects/{pid}/questions/{qid}/predictions").json()
    status = dict(zip(preds["answer_ids"], preds["validation_status"], strict=True))
    assert status[ok_ids[0]] == "human_verified"
    assert status[ans["x1"]["id"]] in ("uncertain", "predicted")
    # Predictions are never written as annotations.
    state = owner.get(f"/api/v1/projects/{pid}/annotations/state", params={"question_ids": [qid]}).json()
    assert sum(1 for c in state["annotator_count"] if c) == 8

    # Undo reverts the BAD batch as a unit.
    r = owner.post(f"/api/v1/projects/{pid}/annotations/undo")
    assert r.status_code == 200 and r.json()["changed"] == 3
    state = owner.get(f"/api/v1/projects/{pid}/annotations/state", params={"question_ids": [qid]}).json()
    assert dict(zip(state["answer_ids"], state["consensus_label"], strict=True))[bad_ids[0]] is None
    history = owner.get(f"/api/v1/projects/{pid}/annotations/history", params={"answer_id": bad_ids[0]}).json()
    assert [e["action"] for e in history["items"]] == ["undo", "set"]
    assert history["items"][1]["undone"] is True
    batches = owner.get(f"/api/v1/projects/{pid}/annotations/history", params={"group": "batch"}).json()
    assert batches["total"] == 3  # OK batch, BAD batch, undo batch
    assert sorted(b["batch_size"] for b in batches["items"]) == [3, 3, 5]

    detail = owner.get(f"/api/v1/projects/{pid}/answers/{ok_ids[0]}/detail").json()
    assert detail["consensus"]["label"] == "OK" and detail["annotations"][0]["comment"] == "fossil fuels"
    assert detail["prediction"]["validation_status"] == "human_verified"


def test_multiple_annotators_conflict_without_overwriting(project, make_user):
    owner, pid, questions = project
    second = make_user("second")
    owner.post(f"/api/v1/projects/{pid}/members", json={"login": "second", "role": "annotator"})
    aid = _answers(owner, pid, questions["q1"]["id"])["ok0"]["id"]
    owner.post(f"/api/v1/projects/{pid}/annotations", json={"answer_ids": [aid], "label": "OK"})
    second.post(f"/api/v1/projects/{pid}/annotations", json={"answer_ids": [aid], "label": "BAD"})
    detail = owner.get(f"/api/v1/projects/{pid}/answers/{aid}/detail").json()
    assert {a["label"] for a in detail["annotations"]} == {"OK", "BAD"}
    assert detail["consensus"]["status"] == "conflict" and detail["consensus"]["label"] is None
    overview = owner.get(f"/api/v1/projects/{pid}/stats/overview").json()
    assert overview["agreement"]["conflicts"] == 1 and overview["totals"]["human_conflict"] == 1
    assert overview["agreement"]["pairs"][0]["shared_items"] == 1
    conflicts = owner.get(f"/api/v1/projects/{pid}/answers", params={"label": "conflict"}).json()
    assert conflicts["total"] == 1


def test_manual_evaluation_review_queue_accept_and_exports(project):
    owner, pid, questions = project
    qid = questions["q1"]["id"]
    ans = _answers(owner, pid, qid)
    owner.post(f"/api/v1/projects/{pid}/annotations", json={"answer_ids": [ans[f"ok{i}"]["id"] for i in range(4)], "label": "OK"})
    owner.post(f"/api/v1/projects/{pid}/annotations", json={"answer_ids": [ans[f"bad{i}"]["id"] for i in range(4)], "label": "BAD"})

    params = {"k": 3, "similarity_threshold": 0.1, "confidence_threshold": 0.6, "min_examples": 2}
    job = owner.post(f"/api/v1/projects/{pid}/evaluations", json={"question_id": qid, "parameters": params}).json()
    assert job["status"] == "completed", job["error_message"]
    run_id = job["result"]["evaluation_run_id"]
    run = owner.get(f"/api/v1/projects/{pid}/evaluations/{run_id}").json()
    assert run["parameters"]["k"] == 3 and run["metrics"]["holdout"]["evaluated"] == 8
    assert owner.post(f"/api/v1/projects/{pid}/evaluations", json={"question_id": qid, "parameters": {"k": 0}}).status_code == 422

    queue = owner.get(f"/api/v1/projects/{pid}/review-queue", params={"question_id": qid}).json()
    assert queue["candidates"] == 8 and queue["items"]
    priorities = [i["priority"] for i in queue["items"]]
    assert priorities == sorted(priorities, reverse=True)

    preds = owner.get(f"/api/v1/projects/{pid}/questions/{qid}/predictions").json()
    predicted = [a for a, s in zip(preds["answer_ids"], preds["validation_status"], strict=True) if s == "predicted"]
    if predicted:
        r = owner.post(f"/api/v1/projects/{pid}/annotations/accept-predictions", json={"answer_ids": predicted, "evaluation_run_id": run_id})
        assert r.status_code == 200 and r.json()["changed"] == len(predicted)
        detail = owner.get(f"/api/v1/projects/{pid}/answers/{predicted[0]}/detail").json()
        assert detail["annotations"][0]["origin"] == "accepted_prediction"

    csv = owner.get(f"/api/v1/projects/{pid}/exports/dataset", params={"format": "csv"})
    assert csv.status_code == 200 and csv.text.splitlines()[0].startswith("question_id,question_text")
    exported = owner.get(f"/api/v1/projects/{pid}/exports/dataset").json()
    assert len(exported["questions"]) == 2 and exported["relations"][0]["type"] == "TRANSLATION"
    assert owner.get(f"/api/v1/projects/{pid}/exports/evaluation", params={"run_id": run_id, "format": "json"}).json()["parameters"]["k"] == 3
    assert "annotator" in owner.get(f"/api/v1/projects/{pid}/exports/annotations").text
    audit = owner.get(f"/api/v1/projects/{pid}/audit").json()
    assert any(i["action"] == "evaluation.run" for i in audit["items"])


def test_projection_versions_clustering_and_search(project):
    owner, pid, questions = project
    qid = questions["q1"]["id"]
    r = owner.post(f"/api/v1/projects/{pid}/projections", json={"question_ids": [qid], "algorithm": "pca", "random_seed": 1})
    assert r.status_code == 202 and r.json()["status"] == "completed" and r.json()["version"] == 2
    r2 = owner.post(f"/api/v1/projects/{pid}/projections", json={"question_ids": [qid], "algorithm": "pca", "random_seed": 1}).json()
    p1 = owner.get(f"/api/v1/projects/{pid}/projections/{r.json()['id']}/points").json()
    p2 = owner.get(f"/api/v1/projects/{pid}/projections/{r2['id']}/points").json()
    assert p1["x"] == p2["x"] and r2["version"] == 3  # same seed + params -> same layout

    job = owner.post(f"/api/v1/projects/{pid}/projections/{r2['id']}/clustering", json={"algorithm": "kmeans", "parameters": {"n_clusters": 3}}).json()
    assert job["status"] == "completed"
    clusters = owner.get(f"/api/v1/projects/{pid}/projections/{r2['id']}/clusters").json()
    assert clusters["n_clusters"] == 3 and sum(c["size"] for c in clusters["clusters"]) == 16
    assert all("annotation_stats" in c for c in clusters["clusters"])

    # English-only model refuses a mixed-language projection; the hashing model is treated as language-agnostic.
    r = owner.post(
        f"/api/v1/projects/{pid}/projections",
        json={"question_ids": [qid, questions["q1-cs"]["id"]], "embedding_model": "sentence-transformers/all-MiniLM-L6-v2"},
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "model_not_multilingual"

    hits = owner.post(f"/api/v1/projects/{pid}/search/semantic", json={"query": "ozone hole", "question_ids": [qid], "k": 3}).json()
    assert len(hits) == 3 and "ozone" in hits[0]["text"]
    aid = _answers(owner, pid, qid)["ok0"]["id"]
    similar = owner.get(f"/api/v1/projects/{pid}/answers/{aid}/similar", params={"k": 3}).json()
    assert len(similar) == 3 and all(s["answer_id"] != aid for s in similar)
    assert similar[0]["similarity"] >= similar[-1]["similarity"]


def test_failed_job_is_recorded(project):
    owner, pid, questions = project
    r = owner.post(f"/api/v1/projects/{pid}/projections", json={"question_ids": [questions["q1"]["id"]], "embedding_model": "sentence-transformers/all-mpnet-base-v2"})
    ps = r.json()
    if ps["status"] != "failed":
        pytest.skip("mpnet embeddings unexpectedly present")
    jobs = owner.get(f"/api/v1/projects/{pid}/jobs").json()
    failed = [j for j in jobs if j["status"] == "failed"]
    assert failed and "No embeddings" in failed[0]["error_message"]


def test_dataset_stats_and_answer_filters(project):
    owner, pid, questions = project
    stats = owner.get(f"/api/v1/projects/{pid}/stats/dataset").json()
    assert stats["answers"] == 18 and stats["duplicates"] == 1
    assert stats["by_language"] == {"en": 16, "cs": 2}
    assert stats["by_model"] == {"demo-llm-alpha": 6}
    r = owner.get(f"/api/v1/projects/{pid}/answers", params={"search": "pizza"}).json()
    assert r["total"] == 1
    assert owner.get(f"/api/v1/projects/{pid}/answers", params={"source_type": "llm"}).json()["total"] == 6
    assert owner.get(f"/api/v1/projects/{pid}/answers", params={"search": "100%_"}).json()["total"] == 0


def test_preview_import_suggests_mapping(project):
    owner, pid, _ = project
    csv = b"question,answer,model\nWhy?,Because,gpt\n"
    r = owner.post(f"/api/v1/projects/{pid}/imports/preview", files={"file": ("x.csv", csv, "text/csv")}).json()
    assert r["suggested_mapping"]["answer_text"] == "answer" and r["answer_count"] == 1
    bad = owner.post(f"/api/v1/projects/{pid}/imports/preview", files={"file": ("x.json", b"{oops", "application/json")})
    assert bad.status_code == 422
