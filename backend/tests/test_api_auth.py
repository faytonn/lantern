def test_register_login_me(client, make_user):
    alice = make_user("alice")
    assert alice.get("/api/v1/auth/me").json()["role"] == "admin"  # the first user becomes admin
    bob = make_user("bob")
    assert bob.get("/api/v1/auth/me").json()["role"] == "user"
    r = client.post("/api/v1/auth/login", json={"login": "BOB@example.org", "password": "correct horse battery"})
    assert r.status_code == 200 and r.json()["user"]["username"] == "bob"


def test_wrong_password_and_missing_token(client, make_user):
    make_user("carol")
    r = client.post("/api/v1/auth/login", json={"login": "carol", "password": "wrong-password"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"
    assert client.get("/api/v1/projects").status_code == 401
    assert client.get("/api/v1/projects", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_duplicate_registration_and_validation(client, make_user):
    make_user("dave")
    r = client.post("/api/v1/auth/register", json={"email": "dave@example.org", "username": "dave2", "password": "longenough"})
    assert r.status_code == 409
    r = client.post("/api/v1/auth/register", json={"email": "not-an-email", "username": "x", "password": "short"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"


def test_password_change(client, make_user):
    eve = make_user("eve")
    assert eve.post("/api/v1/auth/me/password", json={"current_password": "nope", "new_password": "newpassword1"}).status_code == 422
    assert eve.post("/api/v1/auth/me/password", json={"current_password": "correct horse battery", "new_password": "newpassword1"}).status_code == 200
    assert client.post("/api/v1/auth/login", json={"login": "eve", "password": "newpassword1"}).status_code == 200


def test_requests_return_their_db_connection(client, make_user):
    from app.core.db import get_engine

    user = make_user("pooluser")
    for _ in range(5):
        user.get("/api/v1/projects")
    user.get("/api/v1/projects/00000000-0000-0000-0000-000000000000")  # error path (404)
    assert get_engine().pool.checkedout() == 0
    assert client.get("/api/health").json()["db_pool"]["checked_out"] == 0
