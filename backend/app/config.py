from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = ""
    db_ssl: bool = False
    db_ssl_ca: str = ""
    allowed_origin: str = "http://localhost:5173"
    access_key: str = ""


settings = Settings()
