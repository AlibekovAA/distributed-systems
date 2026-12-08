from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from models.category_model import Category
from models.preference_model import UserPreference
from models.user_model import User
from models.user_schemas import UserPreferenceCreate
from pydantic import ValidationError
from services.preference_service import is_onboarding_complete
from sqlalchemy.orm import Session


def preference_payload(db: Session, score: int = 2) -> list[dict[str, int]]:
    categories = db.query(Category).order_by(Category.id).all()
    assert categories
    return [{"category_id": int(category.id), "score": score} for category in categories]


@pytest.mark.parametrize("score", [2, 4, 6, 8, 10])
def test_allowed_scores_are_valid(score: int) -> None:
    assert UserPreferenceCreate(category_id=1, score=score).score == score


@pytest.mark.parametrize("score", [0, 1, 3, 5, 7, 9, 11])
def test_other_scores_are_invalid(score: int) -> None:
    with pytest.raises(ValidationError):
        UserPreferenceCreate(category_id=1, score=score)


def test_empty_preferences_are_rejected(client: TestClient, auth_headers: dict[str, str]) -> None:
    response = client.post("/auth/preferences/save", headers=auth_headers, json=[])

    assert response.status_code == 400
    assert response.json() == {"detail": "Preferences cannot be empty"}


def test_invalid_score_is_rejected(client: TestClient, auth_headers: dict[str, str], clean_db: Session) -> None:
    response = client.post(
        "/auth/preferences/save",
        headers=auth_headers,
        json=preference_payload(clean_db, score=3),
    )

    assert response.status_code == 422


def test_duplicate_categories_are_rejected_atomically(
    client: TestClient, auth_headers: dict[str, str], clean_db: Session
) -> None:
    payload = preference_payload(clean_db)
    response = client.post("/auth/preferences/save", headers=auth_headers, json=[*payload, payload[0]])

    assert response.status_code == 400
    assert response.json()["detail"].startswith("Duplicate category IDs:")
    assert clean_db.query(UserPreference).count() == 0


def test_missing_categories_are_rejected_atomically(
    client: TestClient, auth_headers: dict[str, str], clean_db: Session
) -> None:
    payload = preference_payload(clean_db)
    response = client.post("/auth/preferences/save", headers=auth_headers, json=payload[:-1])

    assert response.status_code == 400
    assert response.json()["detail"].startswith("Missing category IDs:")
    assert clean_db.query(UserPreference).count() == 0


def test_unknown_categories_are_rejected_atomically(
    client: TestClient, auth_headers: dict[str, str], clean_db: Session
) -> None:
    payload = preference_payload(clean_db)
    unknown_id = max(item["category_id"] for item in payload) + 10_000
    response = client.post(
        "/auth/preferences/save",
        headers=auth_headers,
        json=[*payload, {"category_id": unknown_id, "score": 2}],
    )

    assert response.status_code == 400
    assert response.json()["detail"] == f"Unknown category IDs: {unknown_id}"
    assert clean_db.query(UserPreference).count() == 0


def test_full_preferences_complete_onboarding(
    client: TestClient, auth_headers: dict[str, str], clean_db: Session
) -> None:
    save_response = client.post("/auth/preferences/save", headers=auth_headers, json=preference_payload(clean_db))
    check_response = client.get("/auth/preferences/check", headers=auth_headers)

    assert save_response.status_code == 200
    assert save_response.json() == {"success": True}
    assert check_response.status_code == 200
    assert check_response.json() == {"has_preferences": True}


def test_partial_legacy_preferences_do_not_complete_onboarding(
    client: TestClient, auth_headers: dict[str, str], clean_db: Session
) -> None:
    user = clean_db.query(User).one()
    category = clean_db.query(Category).order_by(Category.id).first()
    assert category is not None
    clean_db.add(
        UserPreference(
            user_id=user.id,
            preference_name=category.name,
            preference_value="2",
            source="manual",
        )
    )
    clean_db.commit()

    response = client.get("/auth/preferences/check", headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["has_preferences"] is False
    assert len(response.json()["categories"]) == clean_db.query(Category).count()


def test_computed_preferences_do_not_complete_onboarding(
    client: TestClient, auth_headers: dict[str, str], clean_db: Session
) -> None:
    user = clean_db.query(User).one()
    categories = clean_db.query(Category).all()
    clean_db.add_all(
        [
            UserPreference(
                user_id=user.id,
                preference_name=category.name,
                preference_value="10.0",
                source="computed",
            )
            for category in categories
        ]
    )
    clean_db.commit()

    response = client.get("/auth/preferences/check", headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["has_preferences"] is False


def test_invalid_legacy_manual_score_does_not_complete_onboarding(
    client: TestClient, auth_headers: dict[str, str], clean_db: Session
) -> None:
    user = clean_db.query(User).one()
    categories = clean_db.query(Category).order_by(Category.id).all()
    clean_db.add_all(
        [
            UserPreference(
                user_id=user.id,
                preference_name=category.name,
                preference_value="3" if index == 0 else "2",
                source="manual",
            )
            for index, category in enumerate(categories)
        ]
    )
    clean_db.commit()

    response = client.get("/auth/preferences/check", headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["has_preferences"] is False


def test_new_category_makes_completed_onboarding_incomplete(
    client: TestClient, auth_headers: dict[str, str], clean_db: Session
) -> None:
    save_response = client.post("/auth/preferences/save", headers=auth_headers, json=preference_payload(clean_db))
    assert save_response.status_code == 200

    category = Category(name=f"Temporary {uuid4().hex}")
    clean_db.add(category)
    clean_db.commit()
    try:
        response = client.get("/auth/preferences/check", headers=auth_headers)
        assert response.status_code == 200
        assert response.json()["has_preferences"] is False
        assert int(category.id) in {item["id"] for item in response.json()["categories"]}
    finally:
        clean_db.delete(category)
        clean_db.commit()


def test_removed_category_does_not_leave_onboarding_incomplete(
    client: TestClient, auth_headers: dict[str, str], clean_db: Session
) -> None:
    category = Category(name=f"Temporary {uuid4().hex}")
    clean_db.add(category)
    clean_db.commit()
    save_response = client.post("/auth/preferences/save", headers=auth_headers, json=preference_payload(clean_db))
    assert save_response.status_code == 200

    clean_db.delete(category)
    clean_db.commit()
    response = client.get("/auth/preferences/check", headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == {"has_preferences": True}


def test_saving_preferences_converts_active_computed_values_and_preserves_others(
    client: TestClient, auth_headers: dict[str, str], clean_db: Session
) -> None:
    user = clean_db.query(User).one()
    category = clean_db.query(Category).order_by(Category.id).first()
    assert category is not None
    clean_db.add_all(
        [
            UserPreference(
                user_id=user.id,
                preference_name=category.name,
                preference_value="7.5",
                source="computed",
            ),
            UserPreference(
                user_id=user.id,
                preference_name="Legacy computed category",
                preference_value="5.0",
                source="computed",
            ),
        ]
    )
    clean_db.commit()

    response = client.post("/auth/preferences/save", headers=auth_headers, json=preference_payload(clean_db, score=8))

    assert response.status_code == 200
    clean_db.expire_all()
    active_preference = (
        clean_db.query(UserPreference)
        .filter(UserPreference.user_id == user.id, UserPreference.preference_name == category.name)
        .one()
    )
    legacy_preference = (
        clean_db.query(UserPreference)
        .filter(
            UserPreference.user_id == user.id,
            UserPreference.preference_name == "Legacy computed category",
        )
        .one()
    )
    assert active_preference.source == "manual"
    assert active_preference.preference_value == "8"
    assert legacy_preference.source == "computed"
    assert legacy_preference.preference_value == "5.0"


def test_no_categories_means_onboarding_is_complete() -> None:
    assert is_onboarding_complete([], []) is True
