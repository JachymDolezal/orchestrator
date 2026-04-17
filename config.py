from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    LITELLM_MODEL: str                        # e.g. "anthropic/claude-sonnet-4-6"
    LITELLM_BASE_URL: str = ""                # litellm proxy URL, empty = use provider directly
    LITELLM_API_KEY: str                      # provider or proxy API key
    API_KEY: str                              # bearer token for this orchestrator's API
    MCP_SERVER_URL: str = "http://localhost:8001"
    HOST_URL: str = "0.0.0.0"
    PORT: int = 8000
    DATABASE_URL: str = ""  # postgresql+asyncpg://user:pass@host/db — empty = in-memory store
    WEBHOOK_URL: str = ""             # POST target when an escalation approval is created
    WEBHOOK_SECRET: str = ""          # HMAC-SHA256 signing key for webhook payloads
    APPROVAL_TIMEOUT_SECONDS: int = 3600  # auto-reject after this many seconds (0 = no timeout)
    FAILURE_BUDGET: int = 3              # consecutive tool failures before the plan is aborted
    CORS_ORIGINS: list[str] = ["*"]
