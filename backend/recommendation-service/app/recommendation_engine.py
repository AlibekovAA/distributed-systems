from typing import Any, cast

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.logger import logging
from app.models import History, Product, UserPreferences


class RecommendationEngine:
    def __init__(self, db: Session, user_id: int):
        self.db = db
        self.user_id = user_id
        self._preferences_cache: dict[str, float] | None = None
        logging.debug("Recommendation engine initialized")

    def _get_user_preferences(self) -> dict[str, float]:
        if self._preferences_cache is None:
            prefs = self.db.scalars(select(UserPreferences).where(UserPreferences.user_id == self.user_id)).all()
            self._preferences_cache = {
                cast(str, p.preference_name): float(cast(str, p.preference_value)) for p in prefs
            }
        return self._preferences_cache

    def _calculate_preference_score(self, product: Product) -> float:
        prefs = self._get_user_preferences()
        if not prefs:
            return 0.0

        return max((prefs.get(category.name, 0.0) for category in product.categories), default=0.0)

    def _get_purchase_counts(self, user_id: int | None = None) -> dict[int, int]:
        query = select(History.product_id, func.count(History.id)).group_by(History.product_id)
        if user_id is not None:
            query = query.where(History.user_id == user_id)
        rows = cast(list[tuple[Any, Any]], self.db.execute(query).all())
        return {cast(int, product_id): cast(int, count) for product_id, count in rows}

    def _get_collaborative_scores(self) -> dict[int, float]:
        similar_users = self._find_similar_users()
        if not similar_users:
            return {}

        score_rows = cast(
            list[tuple[Any, Any]],
            self.db.execute(
                select(History.product_id, func.count(History.id))
                .where(History.user_id.in_(similar_users))
                .group_by(History.product_id)
            ).all(),
        )
        scores: dict[int, int] = {cast(int, product_id): cast(int, count) for product_id, count in score_rows}

        total = sum(scores.values()) or 1
        return {pid: count / total for pid, count in scores.items()}

    def _find_similar_users(self, n_similar: int = 10) -> list[int]:
        target_products = select(History.product_id).where(History.user_id == self.user_id).distinct().subquery()
        target_count = self.db.scalar(select(func.count()).select_from(target_products)) or 0
        if target_count == 0:
            return []

        user_product_counts = (
            select(
                History.user_id.label("user_id"),
                func.count(func.distinct(History.product_id)).label("product_count"),
            )
            .where(History.user_id != self.user_id)
            .group_by(History.user_id)
            .subquery()
        )
        overlap_counts = (
            select(
                History.user_id.label("user_id"),
                func.count(func.distinct(History.product_id)).label("overlap_count"),
            )
            .where(
                History.user_id != self.user_id,
                History.product_id.in_(select(target_products.c.product_id)),
            )
            .group_by(History.user_id)
            .subquery()
        )
        similarity = overlap_counts.c.overlap_count / func.sqrt(target_count * user_product_counts.c.product_count)
        similar_users = self.db.execute(
            select(overlap_counts.c.user_id)
            .join(user_product_counts, user_product_counts.c.user_id == overlap_counts.c.user_id)
            .order_by(similarity.desc(), overlap_counts.c.user_id.desc())
            .limit(n_similar)
        ).all()
        return [cast(int, user_id) for (user_id,) in similar_users]

    def get_recommendations(self) -> list[tuple[Product, float]]:
        products = (
            self.db.scalars(
                select(Product)
                .options(joinedload(Product.categories))
                .where(cast(Any, Product.quantity > 0))
                .order_by(Product.id)
            )
            .unique()
            .all()
        )
        if not products:
            return []

        prefs = self._get_user_preferences()
        collab_scores = self._get_collaborative_scores() if prefs else {}
        own_counts = self._get_purchase_counts(self.user_id)
        popularity = self._get_purchase_counts()
        max_own = max(own_counts.values(), default=0) or 1
        recommendations = []
        for product in products:
            product_id = cast(int, product.id)
            pref_score = self._calculate_preference_score(product) / 10.0
            collab_score = collab_scores.get(product_id, 0.0)
            own_score = own_counts.get(product_id, 0) / max_own
            final_score = (pref_score * 0.5) + (collab_score * 0.25) + (own_score * 0.25)
            ranking = (final_score, own_counts.get(product_id, 0), popularity.get(product_id, 0))
            recommendations.append((product, final_score, ranking))
        recommendations.sort(key=lambda item: item[2], reverse=True)
        return [(product, score) for product, score, _ in recommendations]
