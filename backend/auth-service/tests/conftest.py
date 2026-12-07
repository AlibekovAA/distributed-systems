from collections.abc import Generator
from typing import Any

import pytest
from app.core.database import get_db
from app.main import app
from fastapi.testclient import TestClient
from models.user_model import User as UserModel
from sqlalchemy.orm import Session


@pytest.fixture(scope="session")
def client() -> Generator[TestClient, None, None]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="function")
def clean_db() -> Generator[Session, None, None]:
    with get_db() as db:
        db.query(UserModel).delete()
        db.commit()
        yield db
        db.query(UserModel).delete()
        db.commit()


@pytest.fixture
def test_user_data() -> dict[str, Any]:
    return {"email": "test@example.com", "password": "password123", "name": "Test User", "balance": 0}


@pytest.fixture
def registered_user(client: TestClient, test_user_data: dict[str, Any], clean_db: Session) -> dict[str, Any]:
    response = client.post("/auth/register", json=test_user_data)
    assert response.status_code == 200
    return response.json()


@pytest.fixture
def auth_token(client: TestClient, test_user_data: dict[str, Any], registered_user: dict[str, Any]) -> str:
    response = client.post(
        "/auth/login", json={"email": test_user_data["email"], "password": test_user_data["password"]}
    )
    return response.json()["access_token"]


@pytest.fixture
def auth_headers(auth_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {auth_token}"}
