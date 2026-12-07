from typing import Any

import pytest
from app import database
from app.models import User
from sqlalchemy import select


def test_get_db_commits_and_closes_session() -> None:
    database.Base.metadata.create_all(database.engine)
    with database.get_db() as session:
        session.add(User(email="committed@example.com"))
    with database.SessionLocal() as session:
        assert session.scalar(select(User).where(User.email == "committed@example.com")) is not None
    database.Base.metadata.drop_all(database.engine)


def test_get_db_rolls_back_on_error(monkeypatch: pytest.MonkeyPatch) -> None:
    session = MockSession()
    monkeypatch.setattr(database, "SessionLocal", lambda: session)
    with pytest.raises(RuntimeError, match="failure"):
        with database.get_db():
            raise RuntimeError("failure")
    assert session.rolled_back
    assert session.closed


class MockSession:
    def __init__(self) -> None:
        self.rolled_back = False
        self.closed = False

    def commit(self) -> None:
        raise AssertionError("commit must not be called")

    def rollback(self) -> None:
        self.rolled_back = True

    def close(self) -> None:
        self.closed = True

    def __enter__(self) -> "MockSession":
        return self

    def __exit__(self, *_args: Any) -> None:
        self.close()
