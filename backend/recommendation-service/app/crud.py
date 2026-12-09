from typing import Any, cast

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.logger import logging
from app.models import Category, History, ProductCategory, UserPreferences
from app.recommendation_engine import RecommendationEngine


def get_recommendations_for_user(db: Session, user_id: int) -> list[dict]:
    recommendations = RecommendationEngine(db, user_id).get_recommendations()
    return [{**product.to_dict(), "similarity_score": score} for product, score in recommendations]


def update_user_preferences(db: Session, user_id: int) -> None:
    """Update user preferences based on purchase history."""
    logging.info("Updating user preferences")

    category_rows = cast(
        list[tuple[Any, int]],
        db.execute(
            select(Category.name, func.count(History.id))
            .join(ProductCategory, ProductCategory.product_id == History.product_id)
            .join(Category, Category.id == ProductCategory.category_id)
            .where(History.user_id == user_id)
            .group_by(Category.name)
        ).all(),
    )
    category_counts: dict[str, int] = {cast(str, category): count for category, count in category_rows}

    if not category_counts:
        return

    max_count = max(category_counts.values())
    normalized_prefs = {category: (count / max_count) * 10.0 for category, count in category_counts.items()}

    values = [
        {
            "user_id": user_id,
            "preference_name": category,
            "preference_value": str(value),
            "source": "computed",
        }
        for category, value in normalized_prefs.items()
    ]
    insert_factory = sqlite_insert if db.bind and db.bind.dialect.name == "sqlite" else postgresql_insert
    statement = insert_factory(UserPreferences).values(values)
    statement = statement.on_conflict_do_update(
        index_elements=[UserPreferences.user_id, UserPreferences.preference_name],
        set_={"preference_value": statement.excluded.preference_value},
        where=UserPreferences.source == "computed",
    )
    db.execute(statement)

    db.flush()
    logging.info("User preferences updated")
