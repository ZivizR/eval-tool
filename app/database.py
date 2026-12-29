import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    pass


def sqlite_file(url: str) -> Path | None:
    if not url.startswith("sqlite"):
        return None
    if url in {"sqlite://", "sqlite:///:memory:"}:
        return None
    return Path(url.removeprefix("sqlite:///"))


def make_engine(url: str):
    kwargs = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if url in {"sqlite://", "sqlite:///:memory:"}:
            kwargs["poolclass"] = StaticPool
        else:
            path = sqlite_file(url)
            if path is not None and str(path.parent) not in {"", "."}:
                path.parent.mkdir(parents=True, exist_ok=True)
    return create_engine(url, **kwargs)


DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./data/evaltool.db")
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-me")

engine = make_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
