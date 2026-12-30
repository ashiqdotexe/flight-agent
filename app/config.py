from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openrouter_api_key: str = ""
    model: str = "openai/gpt-4o-mini"
    apify_token: str = ""
    apify_actor_id: str = "hvQIZl8JzMFnc9gOo"
    use_mock: bool = True
    # SQLite file by default. For Postgres: postgresql+asyncpg://user:pass@host:5432/dbname
    database_url: str = "sqlite+aiosqlite:///./chat.db"
    # How many stored messages (incl. tool calls/results) are sent to the model each turn
    history_limit: int = 40


settings = Settings()
