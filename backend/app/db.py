"""Database connection."""
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import DATABASE_URL

is_sqlite = DATABASE_URL.startswith("sqlite")
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,  # free Postgres tiers drop idle connections
    connect_args={"check_same_thread": False, "timeout": 15} if is_sqlite else {},
)
SessionLocal = sessionmaker(engine, expire_on_commit=False)

if is_sqlite:
    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")


class Base(DeclarativeBase):
    pass


def get_db():
    """FastAPI dependency: one session per request."""
    with SessionLocal() as db:
        yield db
