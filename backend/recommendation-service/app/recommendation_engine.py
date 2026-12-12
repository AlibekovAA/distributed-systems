from collections import defaultdict
from datetime import UTC, datetime
from math import sqrt
from typing import cast

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, joinedload

from app.models import History, Product, UserInteraction, UserPreferences

EVENT_WEIGHTS = {"view": 1.0, "cart": 3.0, "purchase": 6.0}


class RecommendationEngine:
    def __init__(self, db: Session, user_id: int, now: datetime | None = None) -> None:
        self.db = db
        self.user_id = user_id
        self.now = now or datetime.now(UTC)

    def _similar_users(self) -> list[tuple[int, float]]:
        target = select(History.product_id).where(History.user_id == self.user_id).distinct().subquery()
        target_count = self.db.scalar(select(func.count()).select_from(target)) or 0
        if not target_count:
            return []
        counts = (
            select(History.user_id.label("user_id"), func.count(func.distinct(History.product_id)).label("n"))
            .where(History.user_id != self.user_id)
            .group_by(History.user_id)
            .subquery()
        )
        overlaps = (
            select(History.user_id.label("user_id"), func.count(func.distinct(History.product_id)).label("n"))
            .where(History.user_id != self.user_id, History.product_id.in_(select(target.c.product_id)))
            .group_by(History.user_id)
            .subquery()
        )
        similarity = overlaps.c.n / func.sqrt(target_count * counts.c.n)
        rows = self.db.execute(
            select(overlaps.c.user_id, overlaps.c.n, counts.c.n)
            .join(counts, counts.c.user_id == overlaps.c.user_id)
            .order_by(similarity.desc(), overlaps.c.user_id.desc())
            .limit(10)
        ).all()
        return [
            (int(user_id), overlap / sqrt(target_count * product_count) * overlap / (overlap + 2))
            for user_id, overlap, product_count in rows
        ]

    def _collaborative_scores(self) -> dict[int, float]:
        neighbors = self._similar_users()
        if not neighbors:
            return {}
        weights = dict(neighbors)
        denominator = 0.5 + sum(weights.values())
        rows = cast(
            list[tuple[int, int]],
            self.db.execute(
                select(History.user_id, History.product_id).where(History.user_id.in_(weights)).distinct()
            ).all(),
        )
        scores: dict[int, float] = defaultdict(float)
        for user_id, product_id in rows:
            scores[int(product_id)] += weights[int(user_id)] / denominator
        return dict(scores)

    def _repeat_rates(self) -> dict[int, float]:
        per_buyer = (
            select(
                History.product_id.label("product_id"),
                History.user_id.label("user_id"),
                func.count(func.distinct(History.order_number)).label("orders"),
            )
            .group_by(History.product_id, History.user_id)
            .subquery()
        )
        rows = self.db.execute(
            select(
                per_buyer.c.product_id,
                func.count(per_buyer.c.user_id),
                func.sum(case((per_buyer.c.orders >= 2, 1), else_=0)),
            ).group_by(per_buyer.c.product_id)
        ).all()
        return {int(pid): (int(repeats) + 1) / (int(buyers) + 2) for pid, buyers, repeats in rows}

    def get_recommendations(self) -> list[tuple[Product, float]]:
        products = (
            self.db.scalars(select(Product).options(joinedload(Product.categories)).order_by(Product.id)).unique().all()
        )
        available = [product for product in products if cast(int, product.quantity) > 0]
        if not available:
            return []
        categories_by_product = {
            cast(int, product.id): [cast(str, category.name) for category in product.categories] for product in products
        }
        preferences = self.db.scalars(
            select(UserPreferences).where(UserPreferences.user_id == self.user_id, UserPreferences.source == "manual")
        ).all()
        explicit = {
            cast(str, pref.preference_name): float(cast(str, pref.preference_value)) / 10 for pref in preferences
        }
        purchases = self.db.scalars(select(History).where(History.user_id == self.user_id)).all()
        interactions = self.db.scalars(select(UserInteraction).where(UserInteraction.user_id == self.user_id)).all()
        category_mass: dict[str, float] = defaultdict(float)
        total_weight = 0.0
        latest_purchase: dict[int, datetime] = {}
        events: list[tuple[int, float, datetime]] = []
        for interaction in interactions:
            kind = cast(str, interaction.event_type)
            if kind in EVENT_WEIGHTS:
                events.append(
                    (cast(int, interaction.product_id), EVENT_WEIGHTS[kind], cast(datetime, interaction.occurred_at))
                )
        seen_orders: set[tuple[int, int]] = set()
        for purchase in purchases:
            product_id = cast(int, purchase.product_id)
            order_key = (cast(int, purchase.order_number), product_id)
            if order_key in seen_orders:
                continue
            seen_orders.add(order_key)
            when = cast(datetime, purchase.purchased_at)
            events.append((product_id, EVENT_WEIGHTS["purchase"], when))
            previous = latest_purchase.get(product_id)
            if previous is None or when > previous:
                latest_purchase[product_id] = when
        for product_id, weight, when in events:
            categories = categories_by_product.get(product_id, [])
            if not categories:
                continue
            age_days = max(0.0, (self.now - when.replace(tzinfo=when.tzinfo or UTC)).total_seconds() / 86400)
            decayed = weight * 2 ** (-age_days / 60)
            total_weight += decayed
            for category in categories:
                category_mass[category] += decayed / len(categories)
        max_mass = max(category_mass.values(), default=0.0)
        alpha = 12 / (12 + total_weight)
        collaborative = self._collaborative_scores() if purchases else {}
        repeat_rates = self._repeat_rates() if purchases else {}
        scored: list[tuple[Product, float]] = []
        for product in available:
            product_id = cast(int, product.id)
            categories = categories_by_product[product_id]
            explicit_score = max((explicit.get(category, 0.0) for category in categories), default=0.0)
            implicit_score = (
                max((category_mass[category] / max_mass for category in categories), default=0.0) if max_mass else 0.0
            )
            score = alpha * explicit_score + (1 - alpha) * (
                0.8 * implicit_score + 0.2 * collaborative.get(product_id, 0.0)
            )
            if product_id in latest_purchase:
                last = latest_purchase[product_id]
                days = max(0.0, (self.now - last.replace(tzinfo=last.tzinfo or UTC)).total_seconds() / 86400)
                repeat_rate = repeat_rates.get(product_id, 0.5)
                score *= 0.7 + 0.3 * (repeat_rate + (1 - repeat_rate) * min(days / 90, 1))
            scored.append((product, score))
        scored.sort(key=lambda item: (-item[1], cast(int, item[0].id)))
        return self._diversify(scored, categories_by_product, explicit, category_mass, max_mass)

    @staticmethod
    def _diversify(
        scored: list[tuple[Product, float]],
        categories_by_product: dict[int, list[str]],
        explicit: dict[str, float],
        category_mass: dict[str, float],
        max_mass: float,
    ) -> list[tuple[Product, float]]:
        def leading_category(product: Product) -> str:
            categories = categories_by_product[cast(int, product.id)]
            return max(
                categories,
                key=lambda category: (
                    explicit.get(category, 0.0),
                    category_mass.get(category, 0.0) / max_mass if max_mass else 0.0,
                    category,
                ),
                default="",
            )

        remaining = scored.copy()
        result: list[tuple[Product, float]] = []
        while remaining:
            chosen = 0
            if (
                len(result) < 12
                and len(result) >= 2
                and leading_category(result[-1][0]) == leading_category(result[-2][0])
            ):
                current_category = leading_category(result[-1][0])
                for index, (candidate, score) in enumerate(remaining):
                    if leading_category(candidate) != current_category and score >= 0.9 * remaining[0][1]:
                        chosen = index
                        break
            result.append(remaining.pop(chosen))
        return result
