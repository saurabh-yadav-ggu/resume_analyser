"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Settings for the AI Resume Analyzer backend."""

    APP_NAME: str = "AI Resume Analyzer"
    DEBUG: bool = True
    HOST: str = "127.0.0.1"
    PORT: int = 8000

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = ""
    GOOGLE_API_KEY: str = ""
    CHAT_MODEL: str = "gemini-2.5-flash"
    GEMINI_TIMEOUT_SECONDS: int = 45

    SCORE_WEIGHT_TECHNICAL_SKILLS: float = 0.40
    SCORE_WEIGHT_RELEVANT_EXPERIENCE: float = 0.25
    SCORE_WEIGHT_PROJECTS_ACHIEVEMENTS: float = 0.15
    SCORE_WEIGHT_EDUCATION: float = 0.10
    SCORE_WEIGHT_KEYWORDS: float = 0.10

    CORS_ORIGINS: List[str] = [
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://127.0.0.1:5500",
        "http://localhost:5500",
    ]

    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'resume_analyzer.db').as_posix()}"
    UPLOAD_DIR: str = "uploads"
    MAX_FILE_SIZE_MB: int = 5

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> List[str]:
        """Parse comma-separated or list CORS_ORIGINS values."""
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                import json

                return json.loads(stripped)
            return [origin.strip() for origin in stripped.split(",") if origin.strip()]
        if isinstance(value, list):
            return [str(v).strip() for v in value]
        return []

    @property
    def upload_path(self) -> Path:
        """Resolved path to the uploads directory."""
        path = Path(self.UPLOAD_DIR)
        if not path.is_absolute():
            path = BASE_DIR / path
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def max_file_size_bytes(self) -> int:
        """Maximum allowed upload size in bytes."""
        return self.MAX_FILE_SIZE_MB * 1024 * 1024

    @property
    def effective_gemini_api_key(self) -> str:
        """Return GEMINI_API_KEY if set, otherwise fall back to GOOGLE_API_KEY."""
        return (self.GEMINI_API_KEY or self.GOOGLE_API_KEY).strip()

    @property
    def effective_gemini_model(self) -> str:
        """Return GEMINI_MODEL if set, otherwise fall back to CHAT_MODEL."""
        return (self.GEMINI_MODEL or self.CHAT_MODEL or "gemini-2.5-flash").strip()

    @property
    def score_weights(self) -> dict[str, float]:
        """Return normalized scoring weights summing to 1.0."""
        raw = {
            "technical_skills": max(0.0, self.SCORE_WEIGHT_TECHNICAL_SKILLS),
            "relevant_experience": max(0.0, self.SCORE_WEIGHT_RELEVANT_EXPERIENCE),
            "projects_achievements": max(0.0, self.SCORE_WEIGHT_PROJECTS_ACHIEVEMENTS),
            "education": max(0.0, self.SCORE_WEIGHT_EDUCATION),
            "keywords": max(0.0, self.SCORE_WEIGHT_KEYWORDS),
        }
        total = sum(raw.values())
        if total <= 0:
            return {
                "technical_skills": 0.40,
                "relevant_experience": 0.25,
                "projects_achievements": 0.15,
                "education": 0.10,
                "keywords": 0.10,
            }
        return {key: round(val / total, 4) for key, val in raw.items()}


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
