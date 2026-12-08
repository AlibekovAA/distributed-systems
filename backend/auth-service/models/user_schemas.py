from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

ALLOWED_PREFERENCE_SCORES = frozenset({2, 4, 6, 8, 10})


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8)
    name: str


class UserLogin(BaseModel):
    email: str
    password: str


class Token(BaseModel):
    access_token: str
    token_type: str
    refresh_token: str | None = None


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class User(BaseModel):
    id: int
    email: str
    name: str
    balance: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PasswordChange(BaseModel):
    old_password: str
    new_password: str


class BalanceUpdate(BaseModel):
    amount: int


class BalanceResponse(BaseModel):
    success: bool
    new_balance: int


class UserPreferenceCreate(BaseModel):
    category_id: int
    score: int

    @field_validator("score")
    @classmethod
    def validate_score(cls, score: int) -> int:
        if score not in ALLOWED_PREFERENCE_SCORES:
            raise ValueError("score must be one of: 2, 4, 6, 8, 10")
        return score


PreferenceSubmission = list[UserPreferenceCreate]


class Category(BaseModel):
    id: int
    name: str
