from sqlalchemy.orm import Session

from app.recommendation_engine import RecommendationEngine


def get_recommendations_for_user(db: Session, user_id: int) -> list[dict]:
    recommendations = RecommendationEngine(db, user_id).get_recommendations()
    return [{**product.to_dict(), "similarity_score": score} for product, score in recommendations]
