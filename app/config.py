from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg2://smog:smog@localhost:5432/smogroute"
    # Optional API keys. Leave empty if you do not use that source.
    openweather_api_key: str = ""
    openaq_api_key: str = ""
    aqicn_token: str = ""
    yandex_weather_key: str = ""
    google_weather_key: str = ""
    # Protects every write endpoint. Set a long random value in production; empty = open (development only).
    admin_token: str = ""
    # Language model for the AI brief and assistant. Default: Groq free tier (OpenAI-compatible API).
    # LLM_PROVIDER: none | groq | openai_compatible. The model only writes sentences; numbers come from code.
    llm_provider: str = "groq"
    llm_api_key: str = ""
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_model: str = "openai/gpt-oss-20b"
    llm_timeout: float = 20.0


settings = Settings()
