import logging

import pytest
from app.core import database
from fastapi import HTTPException
from pytest import LogCaptureFixture, MonkeyPatch


class FakeSession:
    def __init__(self) -> None:
        self.rolled_back = False
        self.closed = False

    def rollback(self) -> None:
        self.rolled_back = True

    def close(self) -> None:
        self.closed = True


def test_http_exception_rolls_back_without_database_error_log(
    monkeypatch: MonkeyPatch, caplog: LogCaptureFixture
) -> None:
    session = FakeSession()
    monkeypatch.setattr(database, "SessionLocal", lambda: session)

    with caplog.at_level(logging.ERROR), pytest.raises(HTTPException):
        with database.get_db():
            raise HTTPException(status_code=401, detail="Invalid credentials")

    assert session.rolled_back is True
    assert session.closed is True
    assert "Database session error" not in caplog.messages
