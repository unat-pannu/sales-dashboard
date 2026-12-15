from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = ""
    db_ssl: bool = False
    db_ssl_ca: str = ""
    allowed_origin: str = "http://localhost:5173"
    access_key: str = ""
    insights_provider: str = "rules"
    llm_api_key: str = ""
    llm_model: str = ""
    cache_ttl_seconds: int = 3600
    cache_maxsize: int = 512
    insights_cache_ttl_seconds: int = 86400
    export_rate_limit: str = "10/minute"
    insights_rate_limit: str = "20/minute"


settings = Settings()
