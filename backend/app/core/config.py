"""Application settings, read from environment variables."""
import os
from dataclasses import dataclass, field


def _list(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


@dataclass(frozen=True)
class Settings:
    # The API connects as a non-owner role so PostgreSQL Row-Level Security applies.
    database_url: str = os.getenv(
        "DATABASE_URL", "postgresql+psycopg://terragrid_app:terragrid_app@localhost:5432/terragrid"
    )
    # Owner/admin connection used only for migrations and seeding.
    admin_database_url: str = os.getenv(
        "ADMIN_DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/terragrid"
    )
    app_db_role: str = os.getenv("APP_DB_ROLE", "terragrid_app")
    app_db_password: str = os.getenv("APP_DB_PASSWORD", "terragrid_app")
    jwt_secret: str = os.getenv("JWT_SECRET", "change-me-in-production")
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = int(os.getenv("JWT_EXPIRE_MINUTES", "720"))
    cors_origins: list[str] = field(
        default_factory=lambda: _list(os.getenv("CORS_ORIGINS", "http://localhost:5173"))
    )
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    anthropic_model: str = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")
    max_upload_bytes: int = int(os.getenv("MAX_UPLOAD_BYTES", str(5 * 1024 * 1024)))


settings = Settings()
