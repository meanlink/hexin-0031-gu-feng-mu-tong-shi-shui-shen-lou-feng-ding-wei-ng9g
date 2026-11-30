import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

SOCKET = "/tmp/pgembed/data"
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql://hexin:hexin-local-only@%2Ftmp%2Fpgembed%2Fdata:5432/hexin",
)
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("PROJECT_ID", "hexin-test")
os.environ.setdefault("JWT_SECRET", "0123456789abcdef0123456789abcdef")
os.environ["SEED_DEMO"] = "false"

import fakeredis  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from psycopg.types.json import Jsonb  # noqa: E402

from core import readiness  # noqa: E402
from core.bootstrap import migrate  # noqa: E402
from core.db import transaction  # noqa: E402
from core.passwords import encode_password  # noqa: E402
from domain import tasks  # noqa: E402

readiness.cache = fakeredis.FakeRedis()

APP_TABLES = [
    "audit_events", "jobs", "users",
    "workshop_barrels", "barrel_seams",
    "ring_soaks", "soak_drops",
    "seam_localizations", "seam_scores",
    "seam_repairs", "seam_work", "seam_retests",
    "gauge_directions", "gauge_orientations", "gauge_orientation_scores",
    "seam_repairs", "seam_work", "seam_retests", "seam_repair_basis",
]


@pytest.fixture(scope="session")
def client():
    migrate()
    from main import app
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def clean_db():
    with transaction() as conn:
        conn.execute("TRUNCATE TABLE " + ", ".join(APP_TABLES) + " RESTART IDENTITY CASCADE")
    yield


@pytest.fixture()
def accounts(clean_db):
    created = {}
    with transaction() as conn:
        for role in ("admin", "operator", "viewer"):
            conn.execute(
                "INSERT INTO users(username,password,role) VALUES (%s,%s,%s)",
                (role, encode_password(f"{role}-pw"), role),
            )
            created[role] = f"{role}-pw"
    return created


@pytest.fixture()
def login(client):
    def _login(role, password):
        response = client.post("/auth/login", json={"username": role, "password": password})
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return _login


def drain_jobs():
    from core.errors import DomainError

    results = []
    while True:
        with transaction() as conn:
            job = conn.execute(
                "SELECT id,kind,payload FROM jobs WHERE status='queued' ORDER BY id LIMIT 1 "
                "FOR UPDATE SKIP LOCKED"
            ).fetchone()
            if job is None:
                break
            with conn.transaction():
                try:
                    result = tasks.run(conn, job["kind"], job["payload"])
                except DomainError as exc:
                    conn.execute(
                        "UPDATE jobs SET status='failed', error=%s, completed_at=now() WHERE id=%s",
                        (exc.detail, job["id"]),
                    )
                    results.append({"status": "failed", "error": exc.detail})
                    continue
                conn.execute(
                    "UPDATE jobs SET status='succeeded', result=%s, completed_at=now() WHERE id=%s",
                    (Jsonb(result), job["id"]),
                )
            results.append({"status": "succeeded", "result": result})
    return results
