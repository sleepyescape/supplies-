"""Обёртка над GPT: JSON-ответы, учёт расходов и месячный лимит бюджета.

Работает с любым OpenAI-совместимым API: OPENAI_BASE_URL позволяет подключить
посредника с оплатой в рублях или другую модель без правки кода.
"""
from __future__ import annotations

import json
import re
import logging
from typing import Any, Protocol

from sqlalchemy import func, select

from .config import MODEL_PRICES_USD, settings
from .db import SessionLocal
from .models import LlmUsage, now

log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    pass


class ProviderError(LLMError):
    """Only vetted messages can be shown to users. Never echo headers or response bodies."""


def provider_error(exc: Exception, model: str) -> ProviderError:
    from openai import APIConnectionError, APITimeoutError
    import ssl

    status = getattr(exc, "status_code", None)
    if isinstance(status, int):
        hint = {
            400: "Сервис отклонил параметры запроса. Проверьте доступность модели.",
            401: "Ключ отклонён. Сохраните действующий ключ в «Подключениях».",
            402: "Проверьте баланс аккаунта и оставшийся бюджет конкретного ключа.",
            403: "Нет доступа. Проверьте список разрешённых моделей и ограничения ключа.",
            404: "Модель или адрес API недоступны.",
            429: "Превышен лимит запросов. Подождите минуту и попробуйте снова.",
        }.get(status, "Сервис временно недоступен. Повторите позже." if status >= 500 else "Запрос отклонён.")
        return ProviderError(f"{model} · HTTP {status}. {hint}")
    if isinstance(exc, APITimeoutError):
        return ProviderError(f"{model} не ответила вовремя. Повторите позже.")
    code = f" Код для поддержки: {_root_name(exc)}."
    if isinstance(exc, APIConnectionError):
        cause = exc
        for _ in range(8):
            if isinstance(cause, ssl.SSLError):
                return ProviderError("Не удалось проверить сертификат сервиса ИИ. Проверьте дату и время на ноутбуке. "
                                     "Если антивирус проверяет HTTPS, добавьте api.proxyapi.ru в исключения." + code)
            cause = getattr(cause, "__cause__", None) or getattr(cause, "__context__", None)
        return ProviderError("Нет соединения с сервисом ИИ (api.proxyapi.ru). Проверьте интернет, VPN и антивирус." + code)
    return ProviderError("Не удалось выполнить запрос к модели. Проверьте подключение и баланс." + code)


def _root_name(exc: BaseException) -> str:
    """Class names along the cause chain (never messages: they can carry URLs or keys)."""
    names: list[str] = []
    cur: BaseException | None = exc
    for _ in range(8):
        if cur is None:
            break
        if type(cur).__name__ not in names:
            names.append(type(cur).__name__)
        cur = cur.__cause__ or cur.__context__
    return " → ".join(names[-3:])


def reasoning_effort(model: str, effort: str) -> str:
    """Effort for reasoning models only. Gateways prefix ids ("openai/gpt-5.4-mini"), so look at the base
    name. "minimal" exists only in the first gpt-5 family; later gpt-5.x models get "low"."""
    base = model.rsplit("/", 1)[-1].lower()
    if not effort or not (base.startswith("gpt-5") or re.match(r"o\d", base)):
        return ""
    if effort == "minimal" and re.match(r"gpt-5\.\d", base):
        return "low"
    return effort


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
        # ProxyAPI reserves the cost of the maximum output before forwarding a request.
        if settings.openai_base_url.rstrip("/") == "https://api.proxyapi.ru/v1" and model.startswith("openai/gpt-5"):
            params["max_completion_tokens"] = {"test": 1024, "search_queries": 2048, "score": 4096}.get(purpose, 3072)
        effort = reasoning_effort(model, settings.llm_reasoning_effort)
        if effort:
            params["reasoning_effort"] = effort
        try:
            resp = self.client.chat.completions.create(**params)
        except Exception as exc:  # сеть, ключ, лимиты провайдера
            if getattr(exc, "status_code", None) != 400 or "reasoning_effort" not in params:
                raise provider_error(exc, model) from exc
            # Some models or gateways reject the effort value: retry once with the model's default.
            params.pop("reasoning_effort")
            try:
                resp = self.client.chat.completions.create(**params)
            except Exception as exc2:
                raise provider_error(exc2, model) from exc2

        if not getattr(resp, "choices", None):
            raise ProviderError(f"{model} вернула пустой ответ. Повторите позже.")
        usage = resp.usage
        if usage:
            p_in, p_out = _price(model)
            cost = (usage.prompt_tokens * p_in + usage.completion_tokens * p_out) / 1_000_000
            with SessionLocal() as s:
                s.add(LlmUsage(model=model, purpose=purpose, tokens_in=usage.prompt_tokens,
                               tokens_out=usage.completion_tokens, cost_usd=cost))
                s.commit()

        text = resp.choices[0].message.content
        if not text or resp.choices[0].finish_reason == "length":
            raise ProviderError(f"{model} не завершила ответ. Попробуйте более короткий запрос.")
        try:
            result = json.loads(text)
            if not isinstance(result, dict):
                raise ProviderError("ИИ вернул неожиданный формат данных.")
            return result
        except json.JSONDecodeError as exc:
            raise ProviderError("ИИ вернул ответ в неверном формате.") from exc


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

