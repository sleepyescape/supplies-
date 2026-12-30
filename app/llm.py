"""Обёртка над GPT: JSON-ответы, учёт расходов и месячный лимит бюджета.

Работает с любым OpenAI-совместимым API: OPENAI_BASE_URL позволяет подключить
посредника с оплатой в рублях или другую модель без правки кода.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Protocol

from sqlalchemy import func, select

from .config import MODEL_PRICES_USD, settings
from .db import SessionLocal
from .models import LlmUsage, now

log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    pass


class BudgetExceeded(LLMError):
    pass


class LLM(Protocol):
    def json(self, purpose: str, system: str, user: str, *, fast: bool = False) -> dict[str, Any]: ...


def month_spent_rub(session=None) -> float:
    start = now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    own = session is None
    session = session or SessionLocal()
    try:
        usd = session.scalar(select(func.coalesce(func.sum(LlmUsage.cost_usd), 0.0)).where(LlmUsage.created_at >= start))
        return float(usd or 0.0) * settings.usd_rub
    finally:
        if own:
            session.close()


def _price(model: str) -> tuple[float, float]:
    # ProxyAPI указывает цены в рублях за миллион токенов. Кэш считаем как обычный ввод.
    proxy = {"openai/gpt-5.4-mini": (230, 1370), "openai/gpt-5.4-nano": (61, 380)}
    if model in proxy and settings.openai_base_url.rstrip("/") == "https://api.proxyapi.ru/v1":
        incoming, outgoing = proxy[model]
        return incoming / settings.usd_rub, outgoing / settings.usd_rub
    for name, price in MODEL_PRICES_USD.items():
        if model == name or model.startswith(name + "-"):
            return price
    return settings.llm_price_in, settings.llm_price_out


class OpenAILLM:
    def __init__(self) -> None:
        from openai import OpenAI

        if not settings.openai_api_key:
            raise LLMError("Не задан OPENAI_API_KEY")
        kwargs: dict[str, Any] = {"api_key": settings.openai_api_key, "timeout": 90}
        if settings.openai_base_url:
            kwargs["base_url"] = settings.openai_base_url
        self.client = OpenAI(**kwargs)

    def json(self, purpose: str, system: str, user: str, *, fast: bool = False) -> dict[str, Any]:
        budget = settings.llm_monthly_budget_rub
        if budget and month_spent_rub() >= budget:
            raise BudgetExceeded(f"Месячный лимит на ИИ ({budget:.0f} ₽) исчерпан")

        model = settings.llm_model_fast if fast else settings.llm_model
        params: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_object"},
        }
        effort = settings.llm_reasoning_effort
        if effort and (model.startswith("gpt-5") or model.startswith("o")):
            params["reasoning_effort"] = effort
        try:
            resp = self.client.chat.completions.create(**params)
        except Exception as exc:  # сеть, ключ, лимиты провайдера
            raise LLMError("Сервис ИИ недоступен. Проверьте ключ, модель и баланс.") from exc

        usage = resp.usage
        if usage:
            p_in, p_out = _price(model)
            cost = (usage.prompt_tokens * p_in + usage.completion_tokens * p_out) / 1_000_000
            with SessionLocal() as s:
                s.add(LlmUsage(model=model, purpose=purpose, tokens_in=usage.prompt_tokens,
                               tokens_out=usage.completion_tokens, cost_usd=cost))
                s.commit()

        text = resp.choices[0].message.content or "{}"
        try:
            result = json.loads(text)
            if not isinstance(result, dict):
                raise LLMError("ИИ вернул неожиданный формат данных.")
            return result
        except json.JSONDecodeError as exc:
            raise LLMError("ИИ вернул ответ в неверном формате.") from exc


_llm: LLM | None = None


def get_llm() -> LLM:
    global _llm
    if _llm is None:
        _llm = OpenAILLM()
    return _llm


def set_llm(llm: LLM | None) -> None:
    """Для тестов: подменить ИИ."""
    global _llm
    _llm = llm


def llm_configured() -> bool:
    return _llm is not None or bool(settings.openai_api_key)

