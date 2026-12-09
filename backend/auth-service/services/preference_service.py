from collections import Counter
from collections.abc import Sequence
from typing import cast

from models.category_model import Category
from models.preference_model import UserPreference
from models.user_schemas import ALLOWED_PREFERENCE_SCORES, UserPreferenceCreate
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session


class PreferenceValidationError(ValueError):
    pass


def get_active_categories(db: Session) -> list[Category]:
    return list(db.scalars(select(Category).order_by(Category.id)).all())


def is_onboarding_complete(categories: Sequence[Category], preferences: Sequence[UserPreference]) -> bool:
    if not categories:
        return True

    category_names = {cast(str, category.name) for category in categories}
    valid_preference_names: set[str] = set()
    for preference in preferences:
        name = cast(str, preference.preference_name)
        if name not in category_names or cast(str, preference.source) != "manual":
            continue
        try:
            score = int(cast(str, preference.preference_value))
        except (TypeError, ValueError):
            continue
        if score in ALLOWED_PREFERENCE_SCORES:
            valid_preference_names.add(name)

    return valid_preference_names == category_names


def get_onboarding_status(db: Session, user_id: int) -> tuple[bool, list[Category]]:
    categories = get_active_categories(db)
    if not categories:
        return True, categories

    category_names = [cast(str, category.name) for category in categories]
    preferences = list(
        db.scalars(
            select(UserPreference).where(
                UserPreference.user_id == user_id,
                UserPreference.source == "manual",
                UserPreference.preference_name.in_(category_names),
            )
        ).all()
    )
    return is_onboarding_complete(categories, preferences), categories


def save_user_preferences(db: Session, user_id: int, preferences: Sequence[UserPreferenceCreate]) -> None:
    if not preferences:
        raise PreferenceValidationError("Preferences cannot be empty")

    categories = get_active_categories(db)
    if not categories:
        raise PreferenceValidationError("No categories are available")

    submitted_ids = [preference.category_id for preference in preferences]
    duplicate_ids = sorted(category_id for category_id, count in Counter(submitted_ids).items() if count > 1)
    if duplicate_ids:
        raise PreferenceValidationError(f"Duplicate category IDs: {', '.join(map(str, duplicate_ids))}")

    categories_by_id = {cast(int, category.id): category for category in categories}
    active_ids = set(categories_by_id)
    submitted_id_set = set(submitted_ids)

    unknown_ids = sorted(submitted_id_set - active_ids)
    if unknown_ids:
        raise PreferenceValidationError(f"Unknown category IDs: {', '.join(map(str, unknown_ids))}")

    missing_ids = sorted(active_ids - submitted_id_set)
    if missing_ids:
        raise PreferenceValidationError(f"Missing category IDs: {', '.join(map(str, missing_ids))}")

    scores_by_id = {preference.category_id: preference.score for preference in preferences}
    values = [
        {
            "user_id": user_id,
            "preference_name": cast(str, category.name),
            "preference_value": str(scores_by_id[category_id]),
            "source": "manual",
        }
        for category_id, category in categories_by_id.items()
    ]
    statement = insert(UserPreference).values(values)
    statement = statement.on_conflict_do_update(
        index_elements=[UserPreference.user_id, UserPreference.preference_name],
        set_={"preference_value": statement.excluded.preference_value, "source": "manual"},
    )

    try:
        db.execute(statement)
        db.commit()
    except Exception:
        db.rollback()
        raise
