from typing import Any

from fastapi.testclient import TestClient
from pytest import LogCaptureFixture


class TestAuthenticationFlow:
    def test_successful_login(
        self, client: TestClient, registered_user: dict[str, Any], test_user_data: dict[str, Any]
    ) -> None:
        response = client.post(
            "/auth/login", json={"email": test_user_data["email"], "password": test_user_data["password"]}
        )
        assert response.status_code == 200
        assert "access_token" in response.json()
        assert "refresh_token" in response.json()
        assert response.json()["token_type"] == "bearer"

    def test_invalid_credentials(
        self, client: TestClient, registered_user: dict[str, Any], caplog: LogCaptureFixture
    ) -> None:
        response = client.post("/auth/login", json={"email": "test@example.com", "password": "wrongpassword"})
        assert response.status_code == 401
        assert "Invalid credentials" in response.json()["detail"]
        assert "Database session error" not in caplog.messages

    def test_nonexistent_user_login(self, client: TestClient) -> None:
        response = client.post("/auth/login", json={"email": "nonexistent@example.com", "password": "password123"})
        assert response.status_code == 401

    def test_refresh_token_cannot_access_profile(
        self, client: TestClient, registered_user: dict[str, Any], test_user_data: dict[str, Any]
    ) -> None:
        login_response = client.post(
            "/auth/login", json={"email": test_user_data["email"], "password": test_user_data["password"]}
        )
        refresh_token = login_response.json()["refresh_token"]

        response = client.get("/auth/profile", headers={"Authorization": f"Bearer {refresh_token}"})

        assert response.status_code == 401

    def test_access_token_cannot_refresh(
        self, client: TestClient, registered_user: dict[str, Any], test_user_data: dict[str, Any]
    ) -> None:
        login_response = client.post(
            "/auth/login", json={"email": test_user_data["email"], "password": test_user_data["password"]}
        )
        access_token = login_response.json()["access_token"]

        response = client.post("/auth/token/refresh", json={"refresh_token": access_token})

        assert response.status_code == 401
