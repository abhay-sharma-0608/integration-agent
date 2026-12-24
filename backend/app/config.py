from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_url: str = "https://api.groq.com/openai/v1/chat/completions"
    allowed_origins: str = "http://localhost:3020"
    allowed_hosts: str = "localhost,127.0.0.1"
    database_path: str = "sync.sqlite"
    turso_database_url: str = ""  # the online database; empty means the local file above
    turso_auth_token: str = ""
    vercel: str = ""  # Vercel sets this itself

    max_orders: int = 40  # in one visitor's demo
    # Counted over 24 hours
    network_demos: int = 30  # new demos from one internet connection
    visitor_ai: int = 15  # AI requests
    network_ai: int = 30
    daily_ai: int = 45  # everyone together; Groq's free plan allows about 100 a day, shared with other projects


settings = Settings()
if settings.vercel:
    settings.allowed_hosts = "*"  # Vercel only passes on requests for the app's own addresses
    settings.allowed_origins = ""  # the screens and the API share one address
