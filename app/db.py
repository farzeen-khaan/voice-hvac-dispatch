"""Database engine, session factory and the FastAPI session dependency."""

import os
from collections.abc import Iterator

from sqlalchemy import MetaData, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


def normalize_database_url(url: str) -> str:
    """Hosting platforms hand out 'postgres://' or 'postgresql://' URLs. SQLAlchemy reads
    those as the psycopg2 driver; this project uses psycopg 3."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


CONNECT_TIMEOUT_S = 5


def make_engine(url: str):
    url = normalize_database_url(url)
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False})
    # The per-statement time limit is a database role setting (migration 0003), so it
    # costs no extra round trip per transaction and survives connection poolers.
    connect_args: dict = {"connect_timeout": CONNECT_TIMEOUT_S}
    if is_transaction_pooler(url):
        # psycopg prepares repeated statements on the server connection; behind a
        # transaction-mode pooler the next transaction may land on another connection
        # where that statement doesn't exist.
        connect_args["prepare_threshold"] = None
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        pool_recycle=300,  # hosted Postgres closes idle connections
        connect_args=connect_args,
    )


def is_transaction_pooler(url: str) -> bool:
    """Neon's pooled endpoints have '-pooler' in the host name."""
    host = url.split("@", 1)[-1].split("/", 1)[0]
    return "-pooler" in host


DATABASE_URL = normalize_database_url(os.getenv("DATABASE_URL", "sqlite:///./hvac.db"))
engine = make_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


# Deterministic constraint names: migrations can refer to them on every database.
NAMING = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


def get_session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
