"""Answers added later are placed into existing maps without moving anything; reference answers seed predictions."""

import json

import numpy as np

from app.services.projections.placement import interpolate
from tests.conftest import SMALL_DATASET


def test_interpolate_places_new_points_next_to_their_neighbours():
    old = np.eye(5)[:4]
    xy = np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0], [1.0, 1.0]])
    new = np.array([[0.99, 0.14, 0, 0, 0], [1, 1, 1, 1, 3.0]])
    new /= np.linalg.norm(new, axis=1, keepdims=True)
    pos, clusters, best = interpolate(new, old, xy, [0, 1, 2, 3])
    assert np.linalg.norm(pos[0] - xy[0]) < 0.05 and clusters[0] == 0
    assert best[1] < 0.5 and clusters[1] == -1  # nothing similar placed yet: outlier


def test_new_answers_join_existing_projection_without_moving_it(make_user):
    owner = make_user("owner")
    pid = owner.post("/api/v1/projects", json={"name": "Stable"}).json()["id"]
    files = {"file": ("d.json", json.dumps(SMALL_DATASET).encode(), "application/json")}
    owner.post(f"/api/v1/projects/{pid}/imports", files=files)
    q = next(q for q in owner.get(f"/api/v1/projects/{pid}/questions").json() if q["external_id"] == "q1")
    ps = owner.get(f"/api/v1/projects/{pid}/projections", params={"question_id": q["id"]}).json()
    assert len(ps) == 1
    before = owner.get(f"/api/v1/projects/{pid}/projections/{ps[0]['id']}/points").json()

    more = {"questions": [{"id": "q1", "text": "What causes climate change?", "answers": [
        {"id": "late1", "text": "burning fossil fuels releases carbon dioxide gas into the air", "model": "late-system"},
        {"id": "late2", "text": "the ozone hole lets more heat of the sun in", "model": "late-system"},
    ]}]}
    files = {"file": ("late.json", json.dumps(more).encode(), "application/json")}
    owner.post(f"/api/v1/projects/{pid}/imports", files=files)

    after_sets = owner.get(f"/api/v1/projects/{pid}/projections", params={"question_id": q["id"]}).json()
    assert len(after_sets) == 1, "no new projection version: the map was extended"
    after = owner.get(f"/api/v1/projects/{pid}/projections/{ps[0]['id']}/points").json()
    assert len(after["answer_ids"]) == len(before["answer_ids"]) + 2
    old_pos = {a: (x, y) for a, x, y in zip(before["answer_ids"], before["x"], before["y"], strict=True)}
    for a, x, y, late in zip(after["answer_ids"], after["x"], after["y"], after["placed_later"], strict=True):
        if a in old_pos:
            assert (x, y) == old_pos[a] and not late
        else:
            assert late
    # every point knows which dataset (import) it came from; the answer list filters by it
    assert [d["name"].split(" · ")[0] for d in after["datasets"]] == ["d.json", "late.json"]
    late_idx = after["datasets"].index(next(d for d in after["datasets"] if d["name"].startswith("late.json")))
    assert sum(1 for i in after["dataset_index"] if i == late_idx) == 2
    late_import = after["datasets"][late_idx]["id"]
    assert owner.get(f"/api/v1/projects/{pid}/answers", params={"import_id": late_import}).json()["total"] == 2
    assert owner.get(f"/api/v1/projects/{pid}/answers", params={"import_id": "manual"}).json()["total"] == 0


def test_reference_and_anti_answers_seed_predictions(make_user):
    owner = make_user("owner")
    pid = owner.post("/api/v1/projects", json={"name": "Seeds"}).json()["id"]
    data = {"questions": [{
        "id": "q", "text": "What causes climate change?",
        "reference_answers": ["burning fossil fuels releases carbon dioxide", "greenhouse gases trap heat in the atmosphere"],
        "anti_answers": ["the hole in the ozone layer lets heat in", "the sun is getting much hotter"],
        "answers": [{"text": "fossil fuels burning releases carbon dioxide gas"}, {"text": "the ozone layer hole lets more heat in"}],
    }]}
    files = {"file": ("seeded.json", json.dumps(data).encode(), "application/json")}
    record = owner.post(f"/api/v1/projects/{pid}/imports", files=files).json()
    record = owner.get(f"/api/v1/projects/{pid}/imports/{record['id']}").json()
    assert record["stats"]["labels_imported"] == 4
    qid = owner.get(f"/api/v1/projects/{pid}/questions").json()[0]["id"]
    job = owner.post(
        f"/api/v1/projects/{pid}/evaluations",
        json={"question_id": qid, "parameters": {"k": 2, "min_examples": 2, "similarity_threshold": 0.2, "confidence_threshold": 0.55}},
    ).json()
    assert job["status"] == "completed", job["error_message"]
    answers = {a["text"]: a for a in owner.get(f"/api/v1/projects/{pid}/answers").json()["items"]}
    assert answers["fossil fuels burning releases carbon dioxide gas"]["predicted_label"] == "OK"
    assert answers["the ozone layer hole lets more heat in"]["predicted_label"] == "BAD"
    assert answers["the sun is getting much hotter"]["source_type"] == "reference"
    systems = owner.get(f"/api/v1/projects/{pid}/systems").json()["systems"]
    assert all(s["system"] != "reference (no model)" for s in systems)


def test_manual_answer_with_label(make_user):
    owner = make_user("owner")
    pid = owner.post("/api/v1/projects", json={"name": "Manual"}).json()["id"]
    q = owner.post(f"/api/v1/projects/{pid}/questions", json={"text": "<p>Look at <img src='x.png'></p>"}).json()
    assert q["text_format"] == "html"
    created = owner.post(
        f"/api/v1/projects/{pid}/questions/{q['id']}/answers",
        json={"answers": [{"text": "a known-good answer", "source_type": "reference", "label": "OK"}, {"text": "unlabelled"}]},
    ).json()
    detail = owner.get(f"/api/v1/projects/{pid}/answers/{created[0]['id']}/detail").json()
    assert detail["consensus"]["label"] == "OK" and detail["question"]["text_format"] == "html"
