from decimal import Decimal
from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.modes import Mode, parse_mode


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://trading:trading@localhost:5432/trading"
    redis_url: str = "redis://localhost:6379/0"
    initial_mode: Mode = Mode.PAPER
    starting_equity_sar: Decimal = Field(default=Decimal("5000"), gt=0)
    base_currency: str = "SAR"
    primary_market: str = "US"
    # Telegram bot token from @BotFather. Kept secret: never logged or shown.
    telegram_bot_token: SecretStr | None = None
    # SEC asks automated clients to identify themselves: "Name email". Generic default if unset.
    sec_user_agent: str = "TradingIntelligence personal research tool admin@example.com"
    # Risk per recommended trade (share of account). Default 0.5%; the risk engine refuses > 1%.
    practice_risk_pct: Decimal = Field(default=Decimal("0.005"), gt=0, le=Decimal("0.01"))

    @field_validator("telegram_bot_token", mode="before")
    @classmethod
    def _empty_token(cls, v: object) -> object:
        return None if v is None or str(v).strip() == "" else str(v).strip()

    @field_validator("initial_mode", mode="before")
    @classmethod
    def _mode(cls, v: object) -> Mode:
        return parse_mode(str(v))

    @field_validator("primary_market")
    @classmethod
    def _market(cls, v: str) -> str:
        v = v.upper()
        if v not in {"US", "SA"}:
            raise ValueError("primary_market must be US or SA")
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()
