# app/core/config.py
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str
    SECRET_KEY: str = "dev-only-secret-do-not-use-in-production-0000"
    ENV: str = "development"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    CORS_ORIGINS: str = "http://localhost:3000"

    # file storage (Phase 7): "local" now; "s3" reserved for production
    STORAGE_PROVIDER: str = "local"
    FILE_STORAGE_DIR: str = "uploads"
    MAX_UPLOAD_MB: int = 10

    # email — notifications fall back to in-app + log when SMTP is not configured
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = "noreply@truckcrm.local"
    SMS_ENABLED: bool = False
    # push notifications (Firebase Cloud Messaging); dev outbox when empty
    FCM_SERVER_KEY: str = ""
    # login-free tracking links stay valid this long after issuance
    TRACKING_LINK_EXPIRY_DAYS: int = 14

    # background jobs (APScheduler) — disabled during tests
    ENABLE_SCHEDULER: bool = True

    # tracking & geo (Phase 8): "none" disables external calls entirely
    GEO_PROVIDER: str = "none"
    GEOFENCE_RADIUS_KM: float = 0.5
    PING_RETENTION_DAYS: int = 90
    # how often the dispatch WebSocket pushes without being asked
    WS_PUSH_INTERVAL_SECONDS: float = 1.0

    # hardening (Phase 10)
    RATE_LIMIT_ENABLED: bool = True
    LOGIN_RATE_LIMIT_PER_MINUTE: int = 5
    API_RATE_LIMIT_PER_MINUTE: int = 300
    # error tracking: set a DSN and `pip install sentry-sdk` to activate
    SENTRY_DSN: str = ""

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def email_enabled(self) -> bool:
        return bool(self.SMTP_HOST)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
