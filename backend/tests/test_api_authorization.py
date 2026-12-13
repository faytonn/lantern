def _project(user):
    r = user.post("/api/v1/projects", json={"name": "Study"})
    assert r.status_code == 201
    return r.json()["id"]


def test_non_members_cannot_see_projects(make_user):
    owner, outsider = make_user("owner"), make_user("outsider")
    pid = _project(owner)
    assert outsider.get(f"/api/v1/projects/{pid}").status_code == 404
    assert outsider.get(f"/api/v1/projects/{pid}/questions").status_code == 404
    assert outsider.get("/api/v1/projects").json() == []


def test_roles_are_enforced(make_user):
    owner, viewer, annotator = make_user("owner"), make_user("viewer"), make_user("annot")
    pid = _project(owner)
    q = owner.post(f"/api/v1/projects/{pid}/questions", json={"text": "Why?"}).json()
    a = owner.post(f"/api/v1/projects/{pid}/questions/{q['id']}/answers", json={"answers": [{"text": "Because"}]}).json()[0]
    assert owner.post(f"/api/v1/projects/{pid}/members", json={"login": "viewer", "role": "viewer"}).status_code == 201
    assert owner.post(f"/api/v1/projects/{pid}/members", json={"login": "annot", "role": "annotator"}).status_code == 201

    body = {"answer_ids": [a["id"]], "label": "OK"}
    r = viewer.post(f"/api/v1/projects/{pid}/annotations", json=body)
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
    assert viewer.get(f"/api/v1/projects/{pid}/answers").status_code == 200
    assert annotator.post(f"/api/v1/projects/{pid}/annotations", json=body).status_code == 200
    assert annotator.delete(f"/api/v1/projects/{pid}").status_code == 403
    assert annotator.post(f"/api/v1/projects/{pid}/members", json={"login": "viewer", "role": "owner"}).status_code == 403


def test_cannot_touch_answers_of_another_project(make_user):
    alice, bob = make_user("alice"), make_user("bob")
    pa, pb = _project(alice), _project(bob)
    q = alice.post(f"/api/v1/projects/{pa}/questions", json={"text": "Q"}).json()
    a = alice.post(f"/api/v1/projects/{pa}/questions/{q['id']}/answers", json={"answers": [{"text": "A"}]}).json()[0]
    r = bob.post(f"/api/v1/projects/{pb}/annotations", json={"answer_ids": [a["id"]], "label": "BAD"})
    assert r.status_code == 404
    assert bob.get(f"/api/v1/projects/{pb}/answers/{a['id']}").status_code == 404


def test_last_owner_cannot_be_removed(make_user):
    owner = make_user("owner")
    pid = _project(owner)
    r = owner.patch(f"/api/v1/projects/{pid}/members/{owner.id}", json={"role": "viewer"})
    assert r.status_code == 422
