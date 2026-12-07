"""Database engine and sessions.

PostgreSQL only: the shared Railway database (see C:\\pythonprojects\\shared-pg), reached over its
public address with SSL. The login and schema have the same name (at_dev / at_prod); the login can
use only its own schema, so a local run with the dev login can't touch production.
"""
from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import ALLOW_PROD_LOCAL, DB_SCHEMA, ON_RAILWAY, POSTGRES_URL, check_schema


class Base(DeclarativeBase):
    pass


engine = None
SessionLocal = sessionmaker(autocommit=False, autoflush=False)

if POSTGRES_URL:
    check_schema(DB_SCHEMA, ON_RAILWAY, ALLOW_PROD_LOCAL)
    engine = create_engine(
        POSTGRES_URL,
        pool_pre_ping=True,
        connect_args={
            "sslmode": "require",  # traffic crosses the internet
            "options": f"-csearch_path={DB_SCHEMA}",  # table names stay unqualified
        },
    )
    SessionLocal.configure(bind=engine)


def db_configured() -> bool:
    return engine is not None


def get_db():
    """Yield a database session, closing it after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_login(login: str, schema: str | None, expected: str) -> None:
    """Stop if the database login or active schema doesn't match DB_SCHEMA."""
    if login != expected:
        raise RuntimeError(f"POSTGRES_URL logs in as '{login}' but DB_SCHEMA is '{expected}'. "
                           "Use the login with the same name as the schema.")
    if schema != expected:
        raise RuntimeError(f"Schema '{expected}' doesn't exist or this login can't use it. "
                           "Create it with shared-pg/add_app.py.")


def init_db():
    """Check the login/schema, then create any missing tables. Never alters existing columns.

    The schema itself is created once by shared-pg/add_app.py; the app login can't create schemas.
    """
    from app import models  # noqa: F401  (registers the tables)

    if engine is None:
        return
    with engine.connect() as conn:
        login, schema = conn.execute(text("SELECT current_user, current_schema()")).one()
    check_login(login, schema, DB_SCHEMA)
    Base.metadata.create_all(bind=engine)
