from functools import lru_cache
import os
from pathlib import Path

from pydantic import BaseModel


class Settings(BaseModel):
    app_name: str = "Gmail Organizer"
    base_dir: Path = Path(__file__).resolve().parent
    project_dir: Path = Path(__file__).resolve().parent.parent
    google_oauth_client_id: str | None = None
    google_oauth_client_secret: str | None = None
    google_oauth_redirect_uri: str = "http://localhost:8000/auth/google/callback"
    session_cookie_name: str = "gmail_organizer_session"
    ai_provider: str = "anthropic"
    use_mock_labeler: bool = False
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-sonnet-4-6"
    organizer_sample_limit: int = 5

    @property
    def templates_dir(self) -> Path:
        return self.base_dir / "templates"

    @property
    def static_dir(self) -> Path:
        return self.base_dir / "static"


@lru_cache
def get_settings() -> Settings:
    return Settings(
        google_oauth_client_id=os.getenv("GOOGLE_OAUTH_CLIENT_ID"),
        google_oauth_client_secret=os.getenv("GOOGLE_OAUTH_CLIENT_SECRET"),
        google_oauth_redirect_uri=os.getenv(
            "GOOGLE_OAUTH_REDIRECT_URI",
            "http://localhost:8000/auth/google/callback",
        ),
        session_cookie_name=os.getenv(
            "SESSION_COOKIE_NAME",
            "gmail_organizer_session",
        ),
        ai_provider=os.getenv("AI_PROVIDER", "anthropic"),
        use_mock_labeler=_env_bool("MOCK_LABELER"),
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY"),
        anthropic_model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6"),
        organizer_sample_limit=int(os.getenv("ORGANIZER_SAMPLE_LIMIT", "5")),
    )


def _env_bool(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}
