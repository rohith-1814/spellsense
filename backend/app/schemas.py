from typing import Literal, Optional
import re
from pydantic import BaseModel, Field, field_validator

class CorrectionRequest(BaseModel):
    text: str = Field(min_length=1, max_length=10000)
    mode: Literal["english","general","academic","technical","programming","hinglish","tanglish"] = "english"
    language: str = "English"
    use_local_model: bool = True

class ErrorItem(BaseModel):
    original: str
    corrected: str
    confidence: float = Field(ge=0, le=1)
    reason: str
    category: Literal["spelling","grammar","punctuation","word_choice"]
    start: Optional[int] = None   # character offset in original text
    end: Optional[int] = None     # exclusive end offset

class CorrectionResponse(BaseModel):
    original: str
    corrected: str
    errors: list[ErrorItem]
    total_errors: int
    profile_matches: list[str] = []
    engine: Literal["fallback", "ollama", "openai"] = "fallback"


class CustomCorrectionCreate(BaseModel):
    original: str = Field(min_length=1, max_length=100)
    corrected: str = Field(min_length=1, max_length=100)

    @field_validator("original", "corrected")
    @classmethod
    def strip_value(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Word or correction cannot be blank.")
        return value

class CustomCorrection(BaseModel):
    id: int
    original: str
    corrected: str
    created_at: str


class AccountCreate(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Enter a valid email address.")
        return value


class AccountLogin(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)

class EmailUpdate(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    current_password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Enter a valid email address.")
        return value

class PasswordUpdate(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)

class SessionResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: dict


class UserSettings(BaseModel):
    auto_correct_spelling: bool = True
    auto_correct_punctuation: bool = False
    confidence_threshold: float = Field(default=0.9, ge=0.9, le=1.0)
    save_history: bool = False
    corrections_enabled: bool = True


class CorrectionFeedbackCreate(BaseModel):
    original: str = Field(min_length=1, max_length=200)
    suggested: str = Field(min_length=1, max_length=200)
    category: Literal["spelling", "grammar", "punctuation", "word_choice"]

    @field_validator("original", "suggested")
    @classmethod
    def strip_value(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Text cannot be blank.")
        return value
