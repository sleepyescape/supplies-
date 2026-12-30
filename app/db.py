from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str):
    if url.startswith("sqlite:///") and not url.startswith("sqlite:///:memory:"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
    if url == "sqlite:///:memory:":
        from sqlalchemy.pool import StaticPool

        kwargs["poolclass"] = StaticPool
    return create_engine(url, **kwargs)


engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def init_db(bind=None) -> None:
    from . import models  # noqa: F401  (регистрирует таблицы)

    target = bind if bind is not None else engine
    Base.metadata.create_all(target)
    # Backfill 1.0 installations in place. Existing campaigns keep their original workflow.
    with target.begin() as conn:
        columns = inspect(conn).get_columns("campaigns")
        if not any(c["name"] == "contacts_only" for c in columns):
            conn.exec_driver_sql("ALTER TABLE campaigns ADD COLUMN contacts_only BOOLEAN NOT NULL DEFAULT FALSE")
