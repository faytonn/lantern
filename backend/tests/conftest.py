"""Test setup: a dedicated Postgres database (migrated with Alembic), the hashing encoder, inline jobs."""

import os
import tempfile
import uuid

import pytest

_base_url = os.environ.get("LANTERN_TEST_DATABASE_URL", "postgresql+psycopg://lantern:lantern@127.0.0.1:5434/lantern_test")
os.environ["LANTERN_DATABASE_URL"] = _base_url
os.environ["LANTERN_ENVIRONMENT"] = "test"
os.environ["LANTERN_EMBEDDING_BACKEND"] = "hashing"
os.environ["LANTERN_RUN_JOBS_INLINE"] = "true"
os.environ["LANTERN_JWT_SECRET"] = "test-secret-key-0123456789-abcdefghij"
os.environ["LANTERN_UPLOAD_DIR"] = tempfile.mkdtemp(prefix="lantern-uploads-")
os.environ["LANTERN_LOG_LEVEL"] = "WARNING"
os.environ.setdefault(
    "LANTERN_DEMO_DATASET_PATH", os.path.join(os.path.dirname(__file__), "..", "..", "datasets", "demo", "lantern_demo.json")
)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app.core.db import Base, get_engine, get_sessionmaker  # noqa: E402


def _ensure_database() -> None:
    url = make_url(_base_url)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        if not conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": url.database}):
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()


@pytest.fixture(scope="session", autouse=True)
def database():
    _ensure_database()
    from alembic import command
    from alembic.config import Config

    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "alembic"))
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield
    get_engine().dispose()


@pytest.fixture(autouse=True)
def clean_tables(database):
    yield
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} CASCADE"))


@pytest.fixture
def db():
    session = get_sessionmaker()()
    yield session
    session.close()


@pytest.fixture
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


class ApiUser:
    def __init__(self, client: TestClient, username: str):
        self.client = client
        self.username = username
        r = client.post(
            "/api/v1/auth/register",
            json={"email": f"{username}@example.org", "username": username, "password": "correct horse battery"},
        )
        assert r.status_code == 201, r.text
        self.token = r.json()["access_token"]
        self.id = uuid.UUID(r.json()["user"]["id"])
        self.headers = {"Authorization": f"Bearer {self.token}"}

    def get(self, url, **kw):
        return self.client.get(url, headers=self.headers, **kw)

    def post(self, url, **kw):
        return self.client.post(url, headers=self.headers, **kw)

    def patch(self, url, **kw):
        return self.client.patch(url, headers=self.headers, **kw)

    def delete(self, url, **kw):
        return self.client.delete(url, headers=self.headers, **kw)


@pytest.fixture
def make_user(client):
    return lambda name: ApiUser(client, name)


SMALL_DATASET = {
    "questions": [
        {
            "id": "q1",
            "text": "What causes climate change?",
            "language": "en",
            "answers": [
                *[{"id": f"ok{i}", "text": t, "source": "human"} for i, t in enumerate([
                    "burning fossil fuels releases carbon dioxide",
                    "burning fossil fuels releases lots of carbon dioxide",
                    "greenhouse gases trap heat in the atmosphere",
                    "carbon dioxide from burning fossil fuels traps heat",
                    "greenhouse gases like carbon dioxide trap heat",
                    "fossil fuels burning releases carbon dioxide gas",
                    "emissions of carbon dioxide from fossil fuels",
                    "the greenhouse gases trap the heat in the atmosphere",
                ])],
                *[{"id": f"bad{i}", "text": t, "source": "llm", "model": "demo-llm-alpha"} for i, t in enumerate([
                    "the hole in the ozone layer lets heat in",
                    "the ozone layer hole lets more heat in",
                    "ozone hole in the ozone layer causes the heat",
                    "the sun is getting much hotter every year",
                    "the sun is getting hotter",
                    "the ozone hole lets the heat of the sun in",
                ])],
                {"id": "x1", "text": "I like pizza", "source": "human"},
                {"id": "dup1", "text": "Burning fossil fuels releases carbon dioxide", "source": "human"},
            ],
        },
        {
            "id": "q1-cs",
            "text": "Co způsobuje změnu klimatu?",
            "language": "cs",
            "answers": [{"id": "cs1", "text": "spalování fosilních paliv"}, {"id": "cs2", "text": "ozonová díra"}],
        },
    ],
    "relations": [{"source": "q1", "target": "q1-cs", "type": "TRANSLATION"}],
}
