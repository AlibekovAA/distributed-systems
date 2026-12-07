from typing import Any

from fastapi.testclient import TestClient


class TestPasswordChange:
    def test_successful_password_change(
        self, client: TestClient, auth_headers: dict[str, str], test_user_data: dict[str, Any]
    ) -> None:
        response = client.post(
            "/auth/change-password",
            headers=auth_headers,
            json={"old_password": test_user_data["password"], "new_password": "newpassword123"},
        )
        assert response.status_code == 200
        assert response.json()["message"] == "Password changed successfully"

        login_response = client.post(
            "/auth/login", json={"email": test_user_data["email"], "password": "newpassword123"}
        )
        assert login_response.status_code == 200

    def test_wrong_old_password(self, client: TestClient, auth_headers: dict[str, str]) -> None:
        response = client.post(
            "/auth/change-password",
            headers=auth_headers,
            json={"old_password": "wrongpassword", "new_password": "newpassword123"},
        )
        assert response.status_code == 400
        assert "Invalid old password" in response.json()["detail"]

    def test_password_change_revokes_existing_refresh_token(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        test_user_data: dict[str, Any],
    ) -> None:
        login_response = client.post(
            "/auth/login", json={"email": test_user_data["email"], "password": test_user_data["password"]}
        )
        refresh_token = login_response.json()["refresh_token"]

        change_response = client.post(
            "/auth/change-password",
            headers=auth_headers,
            json={"old_password": test_user_data["password"], "new_password": "newpassword123"},
        )

        assert change_response.status_code == 200
        refresh_response = client.post("/auth/token/refresh", json={"refresh_token": refresh_token})
        assert refresh_response.status_code == 401

    def test_short_new_password(
        self, client: TestClient, auth_headers: dict[str, str], test_user_data: dict[str, Any]
    ) -> None:
        response = client.post(
            "/auth/change-password",
            headers=auth_headers,
            json={"old_password": test_user_data["password"], "new_password": "short"},
        )
        assert response.status_code == 400
        assert "Password must be at least 8 characters long" in response.json()["detail"]

    def test_unauthorized_password_change(self, client: TestClient) -> None:
        response = client.post(
            "/auth/change-password", json={"old_password": "password123", "new_password": "newpassword123"}
        )
        assert response.status_code == 401
