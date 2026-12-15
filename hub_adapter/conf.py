"""Adapter API Settings."""

import uuid
from typing import Annotated

from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class AutostartSettings(BaseModel):
    """Autostart Settings."""

    enabled: bool | None = False  # If False, then autostart is completely disabled
    interval: Annotated[int, Field(gt=0)] | None = 60
    default_project_autostart_policy: bool = False
    projects: dict[str, bool] = {}  # using UUID as key makes JSON angry

    model_config = {"extra": "forbid"}

    @field_validator("projects", mode="before")
    @classmethod
    def normalize_project_ids(cls, v):
        """Validate project ID is a UUID but convert back to string to appease the JSON gods."""
        return {str(uuid.UUID(str(k))): val for k, val in (v or {}).items()}

    def project_allowed(self, project_id: str) -> bool:
        return self.projects.get(project_id, self.default_project_autostart_policy)


class KongCleanupSettings(BaseModel):
    """Settings for the background sweep that deletes Kong analysis consumers once their analysis reaches a terminal
    status.
    """

    interval: Annotated[int, Field(gt=0)] | None = 600

    model_config = {"extra": "forbid"}


class ServiceHealthSettings(BaseModel):
    """Settings for the background routine that probes the downstream services and stores the results in Postgres.
    Only runs when a Postgres connection could be established when the app started.
    """

    interval: Annotated[int, Field(gt=0)] | None = 60
    retention_days: Annotated[int, Field(gt=0)] | None = 30

    model_config = {"extra": "forbid"}


class NodeStatusSettings(BaseModel):
    """Settings for the background routine that reports the node's components and their versions to the Hub.

    The Hub marks a node offline after 5 minutes without a report, so the interval is capped well below that.
    """

    interval: Annotated[int, Field(gt=0, le=240)] | None = 60

    model_config = {"extra": "forbid"}


class UserSettings(BaseSettings):
    """Node configuration settings set by the user."""

    require_data_store: bool | None = True
    autostart: AutostartSettings | None = AutostartSettings()
    kong_cleanup: KongCleanupSettings | None = KongCleanupSettings()
    service_health: ServiceHealthSettings | None = ServiceHealthSettings()
    node_status: NodeStatusSettings | None = NodeStatusSettings()

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        env_nested_delimiter="__",
        frozen=True,
        extra="ignore",
    )


class Settings(BaseSettings):
    """Settings for Hub Adapter API."""

    api_root_path: str = ""
    cors_allowed_origins: Annotated[tuple[str, ...], NoDecode] = ("*",)

    http_proxy: str | None = None
    https_proxy: str | None = None
    no_proxy: str | None = None
    extra_ca_certs: str | None = None

    # IDP Settings
    idp_url: str = "http://localhost:8080"

    # JWKS URI to override the endpoints fetched from the IDP issuer (meant for local testing)
    override_jwks: str | None = None

    # Service URLs
    storage_service_url: str = "http://localhost:8000"
    kong_admin_service_url: str = "http://localhost:8000"
    kong_proxy_service_url: str = "http://localhost:8000"
    podorc_service_url: str = "http://localhost:5000"

    # Optional services
    victoria_logs_url: str | None = None
    container_name_field: str = "kubernetes.container_name"  # Could change depending on log collector
    message_broker_url: str | None = None
    s3_url: str | None = None
    fhir_url: str | None = None
    node_ui_url: str | None = None

    # Deployed version of the node as a whole (e.g. its Helm chart version), reported to the Hub
    node_deployment_version: str | None = None

    # Hub
    hub_auth_service_url: str = "https://auth.privateaim.dev"
    hub_service_url: str = "https://core.privateaim.dev"
    hub_node_client_id: str | None = None
    hub_node_client_secret: str | None = None

    # RBAC
    role_claim_name: str | None = None
    admin_role: str | None = "admin"
    steward_role: str | None = None
    researcher_role: str | None = None

    # Database (user settings persistence)
    postgres_user: str | None = None
    postgres_password: str | None = None
    postgres_db: str | None = None
    postgres_host: str | None = "localhost"
    postgres_port: str | None = "5432"

    postgres_max_connections: Annotated[int, Field(gt=0)] = 20
    postgres_stale_timeout: Annotated[int, Field(gt=0)] = 300
    postgres_pool_timeout: Annotated[float | int, Field(gt=0)] = 10

    # Upstream request timeouts in seconds (both services are sync)
    kong_request_timeout: Annotated[float | int, Field(gt=0)] = 10
    hub_request_timeout: Annotated[float | int, Field(gt=0)] = 10

    # Worker threads available to the synchronous endpoints (default is 40, need >38, this is a safe buffer)
    worker_thread_limit: Annotated[int, Field(gt=0)] = 100

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        frozen=True,
        extra="ignore",  # Needed for unit tests
    )

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def parse_origins(cls, v):
        if isinstance(v, str):
            origins = [origin.strip() for origin in v.split(",") if origin.strip()]
            if not origins:
                raise ValueError("cors_allowed_origins must contain at least one origin")
            return origins
        return v
