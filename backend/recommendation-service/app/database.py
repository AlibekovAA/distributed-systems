from contextlib import contextmanager
from typing import Any, Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from app.config import DATABASE_URL
from app.logger import logging

Base = declarative_base()
database_url = DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)
engine_options: dict[str, Any] = {"pool_pre_ping": True, "pool_recycle": 3600, "hide_parameters": True}
if not database_url.startswith("sqlite"):
    engine_options.update(
        {"pool_size": 5, "max_overflow": 5, "pool_timeout": 10, "connect_args": {"connect_timeout": 5}}
    )
engine = create_engine(database_url, **engine_options)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@contextmanager
def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception as error:
        db.rollback()
        logging.error(
            "Database session error: %s sqlstate=%s",
            type(error).__name__,
            getattr(getattr(error, "orig", None), "pgcode", None),
        )
        raise
    finally:
        db.close()
