from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import cast

import main
import pytest
from app.crud import get_recommendations_for_user
from app.models import Category, History, Product, User, UserInteraction, UserPreferences
from app.recommendation_engine import RecommendationEngine
from sqlalchemy.orm import Session

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def catalog(db: Session) -> tuple[User, Product, Product, Product]:
    user = User(email="first@example.com")
    category_a = Category(name="A")
    category_b = Category(name="B")
    bought = Product(name="P", price=100, quantity=5, categories=[category_a])
    similar = Product(name="Q", price=100, quantity=5, categories=[category_a])
    other = Product(name="R", price=100, quantity=5, categories=[category_b])
    db.add_all([user, bought, similar, other])
    db.flush()
    db.add_all(
        [
            UserPreferences(user_id=user.id, preference_name="A", preference_value="2", source="manual"),
            UserPreferences(user_id=user.id, preference_name="B", preference_value="8", source="manual"),
        ]
    )
    db.commit()
    return user, bought, similar, other


def scores(db: Session, user: User) -> dict[str, float]:
    return {
        cast(str, product.name): score
        for product, score in RecommendationEngine(db, int(user.id), NOW).get_recommendations()
    }


def test_questionnaire_starts_profile_and_purchase_adapts_it(db: Session) -> None:
    user, bought, _, _ = catalog(db)
    assert scores(db, user) == {"R": 0.8, "P": 0.2, "Q": 0.2}
    db.add(History(user_id=user.id, product_id=bought.id, order_number=1, purchased_at=NOW))
    db.commit()
    result = scores(db, user)
    assert result["Q"] == pytest.approx(0.4)
    assert result["R"] == pytest.approx(8 / 15)
    assert result["P"] == pytest.approx(0.32)
    assert db.query(UserPreferences).filter_by(user_id=user.id).count() == 2


def test_response_contains_order_and_scores(db: Session) -> None:
    user, _, _, _ = catalog(db)
    response = get_recommendations_for_user(db, int(user.id))
    assert [product["name"] for product in response] == ["R", "P", "Q"]
    assert response[0]["similarity_score"] == pytest.approx(0.8)
    assert response[0]["categories"] == ["B"]


def test_cold_start_is_explicitly_general(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    user = User(email="cold@example.com")
    db.add(user)
    db.add(Product(name="New", price=100, quantity=5))
    db.commit()
    monkeypatch.setattr(main, "get_db", lambda: db)
    response = main.process_message({"user_id": user.id}, SimpleNamespace(correlation_id="test"))
    assert response["mode"] == "general"
    assert response["recommendations"][0]["similarity_score"] == 0


def test_cart_and_view_have_distinct_weights(db: Session) -> None:
    user, bought, _, _ = catalog(db)
    db.add_all(
        [
            UserInteraction(user_id=user.id, product_id=bought.id, event_type="view", occurred_at=NOW),
            UserInteraction(user_id=user.id, product_id=bought.id, event_type="cart", occurred_at=NOW),
        ]
    )
    db.commit()
    result = scores(db, user)
    assert result["Q"] == pytest.approx((12 * 0.2 + 4 * 0.8) / 16)
    assert result["P"] == pytest.approx(result["Q"])


def test_action_decay_halves_weight_after_sixty_days(db: Session) -> None:
    user, bought, _, _ = catalog(db)
    db.add(
        UserInteraction(user_id=user.id, product_id=bought.id, event_type="view", occurred_at=NOW - timedelta(days=60))
    )
    db.commit()
    assert scores(db, user)["Q"] == pytest.approx((12 * 0.2 + 0.5 * 0.8) / 12.5)


def test_behavior_dominates_after_ten_distinct_purchases(db: Session) -> None:
    user, bought, _, _ = catalog(db)
    db.add(History(user_id=user.id, product_id=bought.id, order_number=1, purchased_at=NOW))
    for order_number in range(2, 11):
        product = Product(name=f"A{order_number}", price=100, quantity=5, categories=bought.categories)
        db.add(product)
        db.flush()
        db.add(History(user_id=user.id, product_id=product.id, order_number=order_number, purchased_at=NOW))
    db.commit()
    result = scores(db, user)
    assert result["Q"] == pytest.approx(0.7)
    assert result["R"] == pytest.approx(2 / 15)


def test_multicategory_purchase_splits_implicit_mass(db: Session) -> None:
    user, bought, _, other = catalog(db)
    bought.categories.append(other.categories[0])
    db.add(History(user_id=user.id, product_id=bought.id, order_number=1, purchased_at=NOW))
    db.commit()
    result = scores(db, user)
    assert result["Q"] == pytest.approx((12 * 0.2 + 6 * 0.8) / 18)
    assert result["R"] == pytest.approx((12 * 0.8 + 6 * 0.8) / 18)


def test_quantity_in_one_order_is_not_counted_twice(db: Session) -> None:
    user, bought, _, _ = catalog(db)
    db.add_all(
        [
            History(user_id=user.id, product_id=bought.id, order_number=1, purchased_at=NOW),
            History(user_id=user.id, product_id=bought.id, order_number=1, purchased_at=NOW),
        ]
    )
    db.commit()
    assert scores(db, user)["Q"] == pytest.approx(0.4)


def test_repeat_rate_uses_distinct_orders_and_mildly_reduces_recent_purchase(db: Session) -> None:
    user, bought, _, _ = catalog(db)
    peer = User(email="peer@example.com")
    db.add(peer)
    db.flush()
    db.add_all(
        [
            History(user_id=user.id, product_id=bought.id, order_number=1, purchased_at=NOW),
            History(user_id=peer.id, product_id=bought.id, order_number=1, purchased_at=NOW),
            History(user_id=peer.id, product_id=bought.id, order_number=2, purchased_at=NOW),
        ]
    )
    db.commit()
    engine = RecommendationEngine(db, int(user.id), NOW)
    assert engine._repeat_rates()[int(bought.id)] == pytest.approx(0.5)
    result = {cast(str, product.name): score for product, score in engine.get_recommendations()}
    assert result["P"] >= 0.7 * result["Q"]


def test_repeat_penalty_expires_after_ninety_days(db: Session) -> None:
    user, bought, _, _ = catalog(db)
    db.add(History(user_id=user.id, product_id=bought.id, order_number=1, purchased_at=NOW - timedelta(days=90)))
    db.commit()
    result = scores(db, user)
    assert result["P"] == pytest.approx(result["Q"])


def test_similarity_is_weighted_and_sparse_overlap_is_shrunk(db: Session) -> None:
    user, bought, similar, _ = catalog(db)
    peer = User(email="peer@example.com")
    db.add(peer)
    db.flush()
    db.add_all(
        [
            History(user_id=user.id, product_id=bought.id, order_number=1, purchased_at=NOW),
            History(user_id=peer.id, product_id=bought.id, order_number=1, purchased_at=NOW),
            History(user_id=peer.id, product_id=similar.id, order_number=1, purchased_at=NOW),
        ]
    )
    db.commit()
    engine = RecommendationEngine(db, int(user.id), NOW)
    assert engine._similar_users()[0][0] == peer.id
    assert 0 < engine._collaborative_scores()[int(similar.id)] < 1


def test_diversity_only_moves_nearby_relevant_product(db: Session) -> None:
    user, bought, similar, other = catalog(db)
    third = Product(name="A3", price=100, quantity=5, categories=bought.categories)
    db.add(third)
    for pref in db.query(UserPreferences).filter_by(user_id=user.id):
        setattr(pref, "preference_value", "10" if pref.preference_name == "A" else "9.5")
    db.commit()
    names = [
        cast(str, product.name) for product, _ in RecommendationEngine(db, int(user.id), NOW).get_recommendations()
    ]
    assert names[:3] == ["P", "Q", "R"]
    assert names[3] == "A3"
    assert similar.quantity > 0 and other.quantity > 0


def test_out_of_stock_is_excluded(db: Session) -> None:
    user, bought, _, _ = catalog(db)
    setattr(bought, "quantity", 0)
    db.commit()
    assert "P" not in scores(db, user)
