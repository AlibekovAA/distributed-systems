from contextlib import contextmanager

from app.core.config import DATABASE_URL
from app.core.logger import logging
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

database_url = DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)

engine = create_engine(
    database_url,
    hide_parameters=True,
    pool_pre_ping=True,
    pool_recycle=3600,
    pool_size=5,
    max_overflow=5,
    pool_timeout=10,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


@contextmanager
def get_db():
    db = SessionLocal()
    try:
        yield db
    except HTTPException:
        db.rollback()
        raise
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


def get_db_dependency():
    with get_db() as db:
        yield db
