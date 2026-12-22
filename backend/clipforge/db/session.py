from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, create_engine

from ..core.config import get_settings

_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        url = f"sqlite:///{get_settings().db_path.as_posix()}"
        _engine = create_engine(url, connect_args={"check_same_thread": False})

        @event.listens_for(_engine, "connect")
        def _pragma(dbapi_conn, _):  # WAL: Worker-Threads und API lesen/schreiben parallel
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA busy_timeout=5000")
            cur.close()

        from . import models  # noqa: F401

        SQLModel.metadata.create_all(_engine)
        _migrate(_engine)
    return _engine


# Spalten, die nach v1 dazugekommen sind: (Tabelle, Spalte, SQL-Typ mit Default)
_ADDED_COLUMNS = [
    ("clip", "virality", "FLOAT NOT NULL DEFAULT 0"),
    ("clip", "virality_info", "JSON DEFAULT '{}'"),
    ("clip", "post", "JSON DEFAULT '{}'"),
    ("export", "virality", "FLOAT NOT NULL DEFAULT 0"),
    ("export", "virality_info", "JSON DEFAULT '{}'"),
    ("export", "published", "JSON DEFAULT '[]'"),
    ("watch", "mode", "VARCHAR NOT NULL DEFAULT 'vod'"),
    ("watch", "clips_per_day", "INTEGER NOT NULL DEFAULT 1"),
    ("watch", "tiktok_account_id", "VARCHAR NOT NULL DEFAULT ''"),
    ("watch", "seen_clips", "JSON DEFAULT '[]'"),
    ("clip", "waiting", "BOOLEAN NOT NULL DEFAULT 0"),
    ("watch", "review", "BOOLEAN NOT NULL DEFAULT 1"),
    ("watch", "tiktok_handle", "VARCHAR NOT NULL DEFAULT ''"),
    ("tiktokaccount", "scopes", "VARCHAR NOT NULL DEFAULT ''"),
]


def _migrate(engine: Engine) -> None:
    """Ergänzt fehlende Spalten in bestehenden Datenbanken (SQLite ALTER TABLE ADD COLUMN)."""
    with engine.begin() as conn:
        for table, col, ddl in _ADDED_COLUMNS:
            cols = {r[1] for r in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            if cols and col not in cols:
                conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def reset_engine() -> None:
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = None


@contextmanager
def session_scope() -> Iterator[Session]:
    with Session(get_engine(), expire_on_commit=False) as s:
        yield s


def get_session() -> Iterator[Session]:
    with Session(get_engine(), expire_on_commit=False) as s:
        yield s
