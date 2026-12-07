from typing import Any

from fastapi.testclient import TestClient


class TestRegistration:
    def test_successful_registration(
        self, client: TestClient, test_user_data: dict[str, Any], clean_db: object
    ) -> None:
        response = client.post("/auth/register", json=test_user_data)
        assert response.status_code == 200
        assert "id" in response.json()
        assert response.json()["email"] == test_user_data["email"]

    def test_duplicate_registration(
        self, client: TestClient, test_user_data: dict[str, Any], registered_user: dict[str, Any]
    ) -> None:
        response = client.post("/auth/register", json=test_user_data)
        assert response.status_code == 400
        assert "Email already registered" in response.json()["detail"]

    def test_invalid_email_registration(self, client: TestClient, test_user_data: dict[str, Any]) -> None:
        test_user_data["email"] = "invalid-email"
        response = client.post("/auth/register", json=test_user_data)
        assert response.status_code == 422

    def test_short_password_registration(self, client: TestClient, test_user_data: dict[str, Any]) -> None:
        test_user_data["password"] = "123"
        response = client.post("/auth/register", json=test_user_data)
        assert response.status_code == 422
