from functools import lru_cache
from typing import Literal, Self

from pydantic import AnyHttpUrl, BaseModel, Field, SecretStr, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEVELOPMENT_JWT_SECRET = "adify-local-only-jwt-secret-change-me"


def _http_origin(value: str, setting: str, *, https_only: bool = True) -> str:
    schemes = ("https",) if https_only else ("https", "http")
    protocol = "HTTPS" if https_only else "HTTP(S)"
    message = f"{setting} must be an {protocol} origin with an explicit host."
    try:
        url = AnyHttpUrl(value)
    except ValidationError:
        raise ValueError(message) from None
    if (
        url.scheme not in schemes
        or not url.host
        or "*" in url.host
        or url.port == 0
        or url.username is not None
        or url.password is not None
        or url.path not in (None, "/")
        or url.query is not None
        or url.fragment is not None
    ):
        raise ValueError(message)
    return str(url).rstrip("/")


def _https_origin(value: str, setting: str) -> str:
    return _http_origin(value, setting)


class SocialOAuthClient(BaseModel):
    client_id: str = Field(min_length=1)
    client_secret: SecretStr


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ADIFY_", extra="ignore", hide_input_in_errors=True
    )

    app_name: str = "Adify API"
    environment: Literal["development", "production"] = "development"
    debug: bool = False
    database_url: str = "postgresql+psycopg://adify:adify-local-only@localhost:5432/adify"
    cors_origins: list[str] = ["http://localhost:5173"]
    # Local development only; every deployed environment must set its own secret.
    jwt_secret: str = DEVELOPMENT_JWT_SECRET
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    refresh_cookie_name: str = Field(default="adify_refresh", pattern=r"^[a-zA-Z0-9_-]+$")
    refresh_cookie_secure: bool = False
    # Local disk for listing attachments; a deployment should mount durable storage here.
    # Their count and size limits are platform settings (FR-113, adify_api.platform_settings).
    storage_dir: str = "storage"
    r2_endpoint_url: str = ""
    # A different host is useful for the Docker S3 test server's browser-facing port.
    r2_public_endpoint_url: str = ""
    r2_bucket: str = ""
    r2_access_key_id: SecretStr = SecretStr("")
    r2_secret_access_key: SecretStr = SecretStr("")
    r2_signed_url_ttl_seconds: int = Field(default=120, ge=1, le=900)
    # Optional previous S3 store for existing private/ keys after an endpoint switch.
    r2_legacy_endpoint_url: str = ""
    r2_legacy_bucket: str = ""
    r2_legacy_access_key_id: SecretStr = SecretStr("")
    r2_legacy_secret_access_key: SecretStr = SecretStr("")
    # The create form and demo data start with this many days; the owner chooses the
    # actual FR-021 expiry date.
    listing_lifetime_days: int = 30
    # FR-041: evidence limits are TBD in the SRS; these are the interim rules.
    max_evidence_files: int = 5
    max_evidence_bytes: int = 10 * 1024 * 1024
    # FR-121: the largest creative where the order's placement preset sets no file size.
    max_creative_bytes: int = 50 * 1024 * 1024
    # FR-041, NFR-SEC-004: ClamAV INSTREAM scanner. An empty host uses the built-in
    # EICAR signature check; a configured but unreachable scanner rejects the upload.
    clamav_host: str = ""
    clamav_port: int = 3310
    clamav_timeout_seconds: float = 15.0
    # The demo-data CLI is opt-in so it cannot accidentally run against a shared database.
    allow_seed: bool = False
    # Mail goes to a local Mailpit by default; Gmail is smtp.gmail.com:587 with STARTTLS
    # and a Google Workspace app password (SW-002).
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_starttls: bool = False
    smtp_username: str | None = None
    smtp_password: str | None = None
    mail_from: str = "Adify <no-reply@adify.local>"
    web_base_url: str = "http://localhost:5173"
    verification_code_minutes: int = 15
    verification_max_attempts: int = 5
    verification_resend_seconds: int = 60
    # FR-081: validity and resend wait are TBD in the SRS; these are the working defaults.
    password_reset_minutes: int = 30
    password_reset_resend_seconds: int = 60
    # FR-068: where a banned user sends an appeal; another moderator or an administrator
    # reviews it.
    support_email: str = "support@adify.local"
    # FR-038, SW-001: Mono acquiring. Empty token means payments are unavailable; a test
    # token from api.monobank.ua works with test cards. Never commit a real token.
    mono_token: str = ""
    mono_api_url: str = "https://api.monobank.ua"
    # Public base URL of this API that Mono can reach for webhooks. Left empty locally,
    # where the order page syncs the invoice status from Mono instead.
    api_public_url: str = ""
    # SW-007: website TXT lookups use the system resolver. Domains under .example and .test
    # go to this host:port instead when it is set, which Compose points at the dev DNS zone.
    dns_test_nameserver: str = ""
    dns_timeout_seconds: float = 6.0
    # FR-071, SW-004: OAuth clients registered with each platform, as JSON such as
    # {"youtube": {"client_id": "...", "client_secret": "..."}}. Never commit a real secret.
    social_oauth_clients: dict[str, SocialOAuthClient] = {}
    # Development: comma-separated platforms without a real client that sign in through the
    # OAuth test provider. The API calls social_mock_url; the browser opens the public URL.
    social_mock_platforms: str = ""
    social_mock_url: str = ""
    social_mock_public_url: str = ""
    # ADY-060 (SW-008): the Firebase service account for Android push, as a path to its JSON
    # file or the JSON itself; the project id is read from it. Empty logs pushes instead of
    # sending them. Never commit a real key.
    fcm_service_account: SecretStr = SecretStr("")
    # Order timeouts and the commission are platform settings an administrator changes
    # without a deployment (FR-113, adify_api.platform_settings).

    @model_validator(mode="after")
    def enforce_production_transport(self) -> Self:
        if self.environment == "production":
            self.web_base_url = _https_origin(self.web_base_url, "ADIFY_WEB_BASE_URL")
            self.api_public_url = _https_origin(self.api_public_url, "ADIFY_API_PUBLIC_URL")
            self.mono_api_url = _https_origin(self.mono_api_url, "ADIFY_MONO_API_URL")
            self.cors_origins = [
                _https_origin(origin, "ADIFY_CORS_ORIGINS") for origin in self.cors_origins
            ]
            if self.web_base_url not in self.cors_origins:
                raise ValueError("ADIFY_CORS_ORIGINS must include ADIFY_WEB_BASE_URL.")
            if not self.jwt_secret.strip() or self.jwt_secret == DEVELOPMENT_JWT_SECRET:
                raise ValueError("Set a deployment secret with ADIFY_JWT_SECRET.")
            if self.social_mock_platforms.strip():
                raise ValueError("The OAuth test provider is for development only.")
            self.refresh_cookie_secure = True
        return self

    @model_validator(mode="after")
    def configure_r2(self) -> Self:
        https_only = self.environment == "production"
        required = (
            self.r2_endpoint_url,
            self.r2_bucket,
            self.r2_access_key_id.get_secret_value(),
            self.r2_secret_access_key.get_secret_value(),
        )
        if any(required) or self.r2_public_endpoint_url:
            if not all(required):
                raise ValueError("Set the R2 endpoint, bucket, and both access keys together.")
            self.r2_endpoint_url = _http_origin(
                self.r2_endpoint_url, "ADIFY_R2_ENDPOINT_URL", https_only=https_only
            )
            if self.r2_public_endpoint_url:
                self.r2_public_endpoint_url = _http_origin(
                    self.r2_public_endpoint_url,
                    "ADIFY_R2_PUBLIC_ENDPOINT_URL",
                    https_only=https_only,
                )
        legacy = (
            self.r2_legacy_endpoint_url,
            self.r2_legacy_bucket,
            self.r2_legacy_access_key_id.get_secret_value(),
            self.r2_legacy_secret_access_key.get_secret_value(),
        )
        if any(legacy):
            if not all(legacy) or not all(required):
                raise ValueError("Configure both the current and previous S3 stores completely.")
            self.r2_legacy_endpoint_url = _http_origin(
                self.r2_legacy_endpoint_url, "ADIFY_R2_LEGACY_ENDPOINT_URL", https_only=https_only
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
