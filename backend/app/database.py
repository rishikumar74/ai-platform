from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import get_settings

settings = get_settings()

connect_args = {"check_same_thread": False} if settings.sqlalchemy_url.startswith("sqlite") else {}
engine = create_engine(settings.sqlalchemy_url, connect_args=connect_args)


if settings.sqlalchemy_url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from . import models  # noqa: F401  (register models)

    Base.metadata.create_all(bind=engine)
    migrate()


# Columns added after version 1. SQLite's create_all() never alters existing tables, so older
# databases get the new columns here. Existing data is kept; this is safe to run on every start.
_ADDED_COLUMNS = {
    "users": {
        "role": "VARCHAR(10) NOT NULL DEFAULT 'user'",
        "is_active": "INTEGER NOT NULL DEFAULT 1",
        "last_login_at": "DATETIME",
    },
    "tasks": {
        "goal_id": "INTEGER REFERENCES goals(id) ON DELETE SET NULL",
        # v3
        "estimated_hours": "REAL",
        "actual_hours": "REAL",
        "started_at": "DATETIME",
    },
}


def migrate() -> None:
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    with engine.begin() as conn:
        for table, columns in _ADDED_COLUMNS.items():
            existing = {c["name"] for c in insp.get_columns(table)}
            for name, ddl in columns.items():
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
