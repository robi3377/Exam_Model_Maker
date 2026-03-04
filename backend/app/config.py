from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

# ---------------------------------------------------------------------------
# Path constants — derived from this file's location inside backend/app/
# ---------------------------------------------------------------------------
_APP_DIR = Path(__file__).resolve().parent        # backend/app/
_BACKEND_DIR = _APP_DIR.parent                    # backend/
_PROJECT_DIR = _BACKEND_DIR.parent               # Exam_Model_Maker/

FRONTEND_DIR: Path = _PROJECT_DIR / "frontend"
UPLOADS_DIR: Path = _BACKEND_DIR / "uploads"
DATA_DIR: Path = _BACKEND_DIR / "data"
STRUCTURES_DIR: Path = DATA_DIR / "structures"
CATEGORIES_DIR: Path = DATA_DIR / "categories"
GENERATED_DIR: Path = DATA_DIR / "generated"


# ---------------------------------------------------------------------------
# Runtime settings — loaded from backend/.env
# ---------------------------------------------------------------------------
class Settings(BaseSettings):
    ai_provider: Literal["openai", "claude", "gemini"] = "openai"

    openai_api_key: str = ""
    openai_model: str = "gpt-4o"

    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-4-6"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
