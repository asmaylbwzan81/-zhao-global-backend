"""
Central settings, loaded from environment variables (Railway sets these).
Nothing secret is ever hard-coded here or committed to git.
"""
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Railway injects this automatically when a Postgres service is linked
    # via a ${{Postgres.DATABASE_URL}} reference variable. Railway's own
    # Postgres URL looks like postgresql://... (sync-style) — normalize it
    # to the asyncpg driver the app actually uses, whatever form it arrives in.
    database_url: str = "postgresql+asyncpg://localhost/zhao_global_dev"

    @field_validator("database_url")
    @classmethod
    def _use_asyncpg_driver(cls, v: str) -> str:
        if v.startswith("postgres://"):
            return "postgresql+asyncpg://" + v[len("postgres://"):]
        if v.startswith("postgresql://"):
            return "postgresql+asyncpg://" + v[len("postgresql://"):]
        return v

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

    # Step 7: how often the background price-sync loop runs. It only ever
    # creates pending sync_revisions rows — never changes a live price by
    # itself, no matter how this is set.
    sync_interval_hours: float = 12.0

    # One-time admin seeding. JSON string, e.g.
    # '[{"username":"ismail","password":"...","role":"owner"}]'
    # Set only as a Railway env var — never committed. The app clears its own
    # need for it after the accounts exist (see main.py startup).
    admin_seed_json: str | None = None


settings = Settings()
