from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    MAX_ITERATIONS: int = 10
    LITELLM_MODEL: str                        # e.g. "anthropic/claude-sonnet-4-6"
    LITELLM_BASE_URL: str = ""                # litellm proxy URL, empty = use provider directly
    LITELLM_API_KEY: str                      # provider or proxy API key
    OIDC_ISSUER_URL: str = ""                 # e.g. http://localhost:8080/realms/orchestrator (Keycloak realm issuer)
    OIDC_AUDIENCE: str = ""                   # expected `aud` claim — this orchestrator's client id / resource identifier
    AUTH_PROVIDER: str = "keycloak"           # selects which RoleMapper extracts roles from verified claims
    AUTH_DISABLED: bool = False               # local-dev only: bypasses OIDC verification with a fixed dev identity
    AUTH_DISABLED_USER_ID: str = "local-dev"
    AUTH_DISABLED_ROLES: list[str] = ["admin"]
    MCP_SERVER_URL: str = "http://localhost:8001"
    MCP_IDENTITY_SECRET: str = ""             # HMAC secret shared with MCP servers — signs the forwarded identity assertion (§3.9)
    MCP_IDENTITY_TTL_SECONDS: int = 60        # short-lived on purpose — minted fresh per tool call
    HOST_URL: str = "0.0.0.0"
    PORT: int = 8000
    DATABASE_URL: str = ""  # postgresql+asyncpg://user:pass@host/db — empty = in-memory store
    WEBHOOK_URL: str = ""             # POST target when an escalation approval is created
    WEBHOOK_SECRET: str = ""          # HMAC-SHA256 signing key for webhook payloads
    APPROVAL_TIMEOUT_SECONDS: int = 3600  # auto-reject after this many seconds (0 = no timeout)
    FAILURE_BUDGET: int = 3              # consecutive tool failures before the plan is aborted
    CORS_ORIGINS: list[str] = ["*"]
