"""
Central settings, loaded from environment variables (Railway sets these).
Nothing secret is ever hard-coded here or committed to git.
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Railway injects this automatically when a Postgres service is linked
    # via a ${{Postgres.DATABASE_URL}} reference variable.
    database_url: str = "postgresql+asyncpg://localhost/zhao_global_dev"

    # Admin auth (ZHAO Admin). Set as real secrets in Railway, never in code.
    admin_jwt_secret: str = "dev-only-insecure-secret-change-me"
    admin_jwt_expire_minutes: int = 60 * 12

    # Supplier credentials — names only here; actual keys live in Railway's
    # environment variables, never in frontend JS, never in this repo.
    cj_api_key: str | None = None
    cj_api_base_url: str = "https://developers.cjdropshipping.com/api2.0/v1"

    # Display currency rule (per Ismail, 2026-12-25): customers see USD only.
    # Internal cost/shipping/margin math happens in whatever the supplier's
    # native currency is, converted to USD at the stored fx_rates row.
    display_currency: str = "USD"

    # Pricing safety rails
    default_margin_percent: float = 15.0
    max_auto_price_change_percent: float = 20.0  # beyond this, force manual review


settings = Settings()
