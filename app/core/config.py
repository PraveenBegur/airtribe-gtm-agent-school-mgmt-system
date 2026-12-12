from pydantic import ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openai_api_key: str
    database_url: str
    langsmith_api_key: str = ""
    langsmith_tracing: bool = False
    google_places_api_key: str = ""
    app_env: str = "development"

    @field_validator("openai_api_key")
    @classmethod
    def require_openai_key(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must contain an OpenAI API key")
        return value.strip()

    @field_validator("database_url")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        try:
            url = make_url(value.strip())
        except (ArgumentError, ValueError):
            raise ValueError("must be a PostgreSQL connection URL") from None
        if url.drivername not in {"postgres", "postgresql", "postgresql+psycopg"}:
            raise ValueError("must use postgres://, postgresql://, or postgresql+psycopg://")
        return url.set(drivername="postgresql+psycopg").render_as_string(hide_password=False)


try:
    settings = Settings()
except ValidationError as exc:
    details = "\n".join(
        f"{'.'.join(str(part).upper() for part in error['loc'])}: {error['msg']}"
        for error in exc.errors(include_input=False, include_context=False, include_url=False)
    )
    raise SystemExit(f"Application configuration error.\n{details}") from None
