from app.crud import get_recommendations_for_user, update_user_preferences
from app.models import Category, History, Product, User, UserPreferences
from app.recommendation_engine import RecommendationEngine
from sqlalchemy.orm import Session


def seed_interactions(db: Session) -> int:
    first_user = User(email="first@example.com")
    second_user = User(email="second@example.com")
    category = Category(name="Phones")
    first_product = Product(name="First", price=100, quantity=5, categories=[category])
    second_product = Product(name="Second", price=200, quantity=5, categories=[category])
    db.add_all([first_user, second_user, first_product, second_product])
    db.flush()
    db.add_all(
        [
            History(user_id=first_user.id, product_id=first_product.id, order_number=1),
            History(user_id=second_user.id, product_id=first_product.id, order_number=1),
            History(user_id=second_user.id, product_id=second_product.id, order_number=1),
            UserPreferences(
                user_id=first_user.id,
                preference_name=category.name,
                preference_value="3",
                source="manual",
            ),
        ]
    )
    db.commit()
    return int(first_user.id)


def test_similar_users_are_calculated_from_existing_interactions(db: Session) -> None:
    user_id = seed_interactions(db)
    assert RecommendationEngine(db, user_id)._find_similar_users() == [2]


def test_recommendations_keep_product_response_shape_and_score_order(db: Session) -> None:
    user_id = seed_interactions(db)
    recommendations = get_recommendations_for_user(db, user_id)
    assert len(recommendations) == 2
    assert all("similarity_score" in product for product in recommendations)
    assert recommendations[0]["similarity_score"] >= recommendations[1]["similarity_score"]


def test_manual_preferences_are_not_overwritten(db: Session) -> None:
    user_id = seed_interactions(db)
    update_user_preferences(db, user_id)
    preference = db.query(UserPreferences).filter(UserPreferences.user_id == user_id).one()
    assert float(preference.preference_value) == 3.0


def test_computed_preferences_are_updated_from_purchase_categories(db: Session) -> None:
    user_id = seed_interactions(db)
    preference = db.query(UserPreferences).filter(UserPreferences.user_id == user_id).one()
    setattr(preference, "source", "computed")
    setattr(preference, "preference_value", "1")
    db.commit()
    update_user_preferences(db, user_id)
    db.refresh(preference)
    assert float(preference.preference_value) == 10.0


def test_user_without_history_has_no_similar_users_or_preferences(db: Session) -> None:
    user = User(email="empty@example.com")
    db.add(user)
    db.commit()
    engine = RecommendationEngine(db, int(user.id))
    assert engine._find_similar_users() == []
    assert engine._get_collaborative_scores() == {}
    update_user_preferences(db, int(user.id))
    assert db.query(UserPreferences).count() == 0


def test_empty_catalog_returns_no_recommendations(db: Session) -> None:
    assert RecommendationEngine(db, 1).get_recommendations() == []


def test_products_without_preferences_have_zero_score(db: Session) -> None:
    user = User(email="user@example.com")
    product = Product(name="Available", price=10, quantity=1)
    unavailable = Product(name="Unavailable", price=20, quantity=0)
    db.add_all([user, product, unavailable])
    db.commit()
    recommendations = RecommendationEngine(db, int(user.id)).get_recommendations()
    assert recommendations == [(product, 0.0)]
