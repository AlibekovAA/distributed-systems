from app.core.database import Base
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.sql import func


class UserPreference(Base):
    __tablename__ = "user_preferences"
    __table_args__ = (UniqueConstraint("user_id", "preference_name", name="uq_user_preferences_user_name"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    preference_name = Column(String(255), nullable=False)
    preference_value = Column(String(255), nullable=False)
    source = Column(String(16), nullable=False, default="manual")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
