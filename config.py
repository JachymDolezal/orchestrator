from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    MAX_ITERATIONS: int = 10
    LITELLM_MODEL: str = "vertex/gemini-3.1-flash-lite@eu"
    LITELLM_BASE_URL: str = ""
    LITELLM_API_KEY: str
    OIDC_ISSUER_URL: str = ""
    OIDC_AUDIENCE: str = ""
    AUTH_PROVIDER: str = "keycloak"
    AUTH_DISABLED: bool = False
    AUTH_DISABLED_USER_ID: str = "local-dev"
    AUTH_DISABLED_ROLES: list[str] = ["admin"]
    MCP_SERVER_URL: str = "http://localhost:8001"
    MCP_IDENTITY_SECRET: str = ""
    MCP_IDENTITY_TTL_SECONDS: int = 60
    HOST_URL: str = "0.0.0.0"
    PORT: int = 8000
    DATABASE_URL: str = ""
    WEBHOOK_URL: str = ""
    WEBHOOK_SECRET: str = ""
    APPROVAL_TIMEOUT_SECONDS: int = 3600
    FAILURE_BUDGET: int = 3
    CORS_ORIGINS: list[str] = ["*"]
