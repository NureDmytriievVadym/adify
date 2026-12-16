from functools import lru_cache
from typing import Literal, Self

from pydantic import AnyHttpUrl, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEVELOPMENT_JWT_SECRET = "adify-local-only-jwt-secret-change-me"


def _https_origin(value: str, setting: str) -> str:
    message = f"{setting} must be an HTTPS origin with an explicit host."
    try:
        url = AnyHttpUrl(value)
    except ValidationError:
        raise ValueError(message) from None
    if (
        url.scheme != "https"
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
    refresh_cookie_secure: bool = False
    # Local disk for listing attachments; a deployment should mount durable storage here.
    # Their count and size limits are platform settings (FR-113, adify_api.platform_settings).
    storage_dir: str = "storage"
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
            self.refresh_cookie_secure = True
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
