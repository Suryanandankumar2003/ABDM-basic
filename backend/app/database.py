from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from app.config import settings

is_sqlite = settings.database_url.startswith("sqlite")
engine = create_engine(settings.database_url, connect_args={"check_same_thread": False} if is_sqlite else {})
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

if is_sqlite:
    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, record):
        # SQLite ignores foreign keys unless every new connection switches them on.
        connection.execute("PRAGMA foreign_keys=ON")


class Base(DeclarativeBase):
    pass


def get_db():
    """FastAPI dependency that opens one database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
