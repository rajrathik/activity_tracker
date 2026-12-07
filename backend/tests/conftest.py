"""Test fixtures. Tests use in-memory SQLite and never touch Railway."""
import os

# Blank before the app is imported, so backend/.env can't point tests at Railway
# or switch on the local test sign-in.
os.environ["POSTGRES_URL"] = ""
os.environ["DEV_USER_EMAIL"] = ""
os.environ["ANTHROPIC_API_KEY"] = ""

import pytest  # noqa: E402
from fastapi import HTTPException, Request  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, event  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app import models  # noqa: E402,F401
from app.api import app, limiter  # noqa: E402
from app.auth import current_user  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.models import User  # noqa: E402


def _engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(bind=engine)
    return engine


@pytest.fixture(autouse=True)
def no_real_ai_calls(monkeypatch):
    """Tests never call the real AI; a test that needs it installs a fake answer."""
    from app import ai_extract, ai_occasions, ai_transcribe

    def refuse(*args):
        raise AssertionError("A test tried to call the real AI")

    monkeypatch.setattr(ai_extract, "call_model", refuse)
    monkeypatch.setattr(ai_transcribe, "call_model", refuse)
    monkeypatch.setattr(ai_occasions, "call_model", refuse)


@pytest.fixture
def db():
    engine = _engine()
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture
def api():
    """Returns a function giving a TestClient that acts as a given family member ('anna', 'ben')
    or, with None, as a signed-out visitor. All clients share one in-memory database."""
    engine = _engine()
    Session = sessionmaker(bind=engine)
    with Session() as s:
        s.add_all([User(email="anna@example.com", name="Anna"),
                   User(email="ben@example.com", name="Ben")])
        s.commit()

    def get_test_db():
        session = Session()
        try:
            yield session
        finally:
            session.close()

    def as_user(request: Request):
        # Each test client names its user in a header; no header behaves like the real check.
        name = request.headers.get("x-test-user")
        if not name:
            raise HTTPException(status_code=401, detail="Not signed in")
        with Session() as s:
            user = s.query(User).filter_by(name=name.capitalize()).one()
            s.expunge(user)
            return user

    def client_as(name: str | None) -> TestClient:
        return TestClient(app, headers={"x-test-user": name} if name else {})

    app.dependency_overrides[get_db] = get_test_db
    app.dependency_overrides[current_user] = as_user
    limiter.enabled = False
    yield client_as
    limiter.enabled = True
    app.dependency_overrides.clear()
    engine.dispose()
