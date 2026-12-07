from fastapi.testclient import TestClient


class TestBalanceOperations:
    def test_successful_balance_add(self, client: TestClient, auth_headers: dict[str, str]) -> None:
        initial_profile = client.get("/auth/profile", headers=auth_headers)
        initial_balance = initial_profile.json()["balance"]

        response = client.post("/auth/add-balance", headers=auth_headers, json={"amount": 1000})
        assert response.status_code == 200
        assert response.json()["success"] is True
        assert response.json()["new_balance"] == initial_balance + 1000

        profile_response = client.get("/auth/profile", headers=auth_headers)
        assert profile_response.json()["balance"] == initial_balance + 1000

    def test_negative_amount(self, client: TestClient, auth_headers: dict[str, str]) -> None:
        response = client.post("/auth/add-balance", headers=auth_headers, json={"amount": -100})
        assert response.status_code == 400
        assert "Amount must be positive" in response.json()["detail"]

    def test_zero_amount(self, client: TestClient, auth_headers: dict[str, str]) -> None:
        response = client.post("/auth/add-balance", headers=auth_headers, json={"amount": 0})
        assert response.status_code == 400
        assert "Amount must be positive" in response.json()["detail"]

    def test_unauthorized_balance_add(self, client: TestClient) -> None:
        response = client.post("/auth/add-balance", json={"amount": 1000})
        assert response.status_code == 401

    def test_multiple_balance_updates(self, client: TestClient, auth_headers: dict[str, str]) -> None:
        initial_profile = client.get("/auth/profile", headers=auth_headers)
        initial_balance = initial_profile.json()["balance"]

        first_response = client.post("/auth/add-balance", headers=auth_headers, json={"amount": 1000})
        assert first_response.status_code == 200
        assert first_response.json()["new_balance"] == initial_balance + 1000

        second_response = client.post("/auth/add-balance", headers=auth_headers, json={"amount": 500})
        assert second_response.status_code == 200
        assert second_response.json()["new_balance"] == initial_balance + 1500
