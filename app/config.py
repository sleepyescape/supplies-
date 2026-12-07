"""Настройки из переменных окружения (.env)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv() -> None:
    path = Path(os.environ.get("ENV_FILE", ".env"))
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


# Цены моделей, долларов за 1 млн токенов: (вход, выход).
# Если модели нет в списке, расход считается по LLM_PRICE_IN / LLM_PRICE_OUT.
MODEL_PRICES_USD: dict[str, tuple[float, float]] = {
    "gpt-5-nano": (0.05, 0.40),
    "gpt-5-mini": (0.25, 2.00),
    "gpt-4.1-nano": (0.10, 0.40),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4o-mini": (0.15, 0.60),
}


@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL", "sqlite:///./data/app.db"))
    secret_key: str = field(default_factory=lambda: _env("SECRET_KEY", "dev-secret-change-me"))
    base_url: str = field(default_factory=lambda: _env("BASE_URL", "http://localhost:8000"))

    # ИИ: любой OpenAI-совместимый API (OpenAI, российский посредник с оплатой в рублях и т. п.)
    openai_api_key: str = field(default_factory=lambda: _env("OPENAI_API_KEY"))
    openai_base_url: str = field(default_factory=lambda: _env("OPENAI_BASE_URL"))
    llm_model: str = field(default_factory=lambda: _env("LLM_MODEL", "gpt-5-mini"))
    llm_model_fast: str = field(default_factory=lambda: _env("LLM_MODEL_FAST", "gpt-5-nano"))
    llm_reasoning_effort: str = field(default_factory=lambda: _env("LLM_REASONING_EFFORT", "minimal"))
    llm_price_in: float = field(default_factory=lambda: float(_env("LLM_PRICE_IN", "0.25")))
    llm_price_out: float = field(default_factory=lambda: float(_env("LLM_PRICE_OUT", "2.0")))
    usd_rub: float = field(default_factory=lambda: float(_env("USD_RUB", "100")))
    # Сколько рублей в месяц можно потратить на ИИ (на всех пользователей). 0 — без лимита.
    llm_monthly_budget_rub: float = field(default_factory=lambda: float(_env("LLM_MONTHLY_BUDGET_RUB", "2500")))

    # Поиск
    yandex_maps_api_key: str = field(default_factory=lambda: _env("YANDEX_MAPS_API_KEY"))
    twogis_api_key: str = field(default_factory=lambda: _env("TWOGIS_API_KEY"))
    dadata_api_key: str = field(default_factory=lambda: _env("DADATA_API_KEY"))
    osm_search: bool = field(default_factory=lambda: _env("OSM_SEARCH", "true").lower() in ("1", "true", "yes"))

    # Уведомления: бот MAX (business.max.ru → чат-боты) и/или Telegram (@BotFather)
    max_bot_token: str = field(default_factory=lambda: _env("MAX_BOT_TOKEN"))
    max_bot_username: str = field(default_factory=lambda: _env("MAX_BOT_USERNAME"))
    max_api_url: str = field(default_factory=lambda: _env("MAX_API_URL", "https://platform-api2.max.ru"))
    telegram_bot_token: str = field(default_factory=lambda: _env("TELEGRAM_BOT_TOKEN"))
    telegram_bot_username: str = field(default_factory=lambda: _env("TELEGRAM_BOT_USERNAME"))

    # Работа фонового процесса
    worker_interval_sec: int = field(default_factory=lambda: int(_env("WORKER_INTERVAL_SEC", "60")))
    worker_enabled: bool = field(default_factory=lambda: _env("WORKER_ENABLED", "1") == "1")
    followup_after_hours: int = field(default_factory=lambda: int(_env("FOLLOWUP_AFTER_HOURS", "72")))
    relevance_threshold: int = field(default_factory=lambda: int(_env("RELEVANCE_THRESHOLD", "50")))
    # MAX через шлюз: потолок новых диалогов в день, пауза между первыми сообщениями, рабочие часы (МСК)
    max_daily_limit: int = field(default_factory=lambda: int(_env("MAX_DAILY_LIMIT", "20")))
    max_min_gap_sec: int = field(default_factory=lambda: int(_env("MAX_MIN_GAP_SEC", "240")))
    work_hours: str = field(default_factory=lambda: _env("WORK_HOURS", "9-19"))
    # Режим «ищу покупателей»: потолок новых писем в день (персональные предложения, не рассылка)
    sell_daily_limit: int = field(default_factory=lambda: int(_env("SELL_DAILY_LIMIT", "10")))
    max_suppliers_per_campaign: int = field(default_factory=lambda: int(_env("MAX_SUPPLIERS_PER_CAMPAIGN", "40")))


settings = Settings()
