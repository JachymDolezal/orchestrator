from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ServiceToken(BaseModel):
    """A machine caller's static bearer token. Only its SHA-256 is configured,
    so the orchestrator never holds a token it could leak in a usable form."""
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    roles: list[str] = []


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    MAX_ITERATIONS: int = 10
    LLM_MODEL: str = "vertex/gemini-3.1-flash-lite@eu"
    LLM_BASE_URL: str = ""
    LLM_API_KEY: str
    OIDC_ISSUER_URL: str = ""
    # Several accepted issuers, comma-separated; takes precedence over
    # OIDC_ISSUER_URL. Each token is checked against the one it names.
    OIDC_ISSUER_URLS: str = ""
    OIDC_AUDIENCE: str = ""
    # How roles are read from a verified token: "keycloak" (realm_access.roles)
    # or "bailey" (the groups claim, Bailey group slugs).
    AUTH_PROVIDER: str = "keycloak"
    # AUTH_PROVIDER=bailey: the Bailey group whose members are orchestrator
    # admins. Empty = no signed-in person is admin (service tokens still can be).
    BAILEY_ADMIN_GROUP: str = ""
    AUTH_DISABLED: bool = False
    AUTH_DISABLED_USER_ID: str = "local-dev"
    AUTH_DISABLED_ROLES: list[str] = ["admin"]
    # Default MCP server for agents that name none. Empty = such agents get no tools.
    MCP_SERVER_URL: str = "http://localhost:8001"
    # Opt-in machine callers, keyed by name, e.g. as JSON in the environment:
    #   {"coding-agent": {"sha256": "<hex sha256 of the token>", "roles": ["admin"]}}
    # A matching bearer authenticates as user_id "service:<name>" with these roles.
    SERVICE_TOKENS: dict[str, ServiceToken] = {}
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
