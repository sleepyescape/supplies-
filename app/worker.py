"""Фоновый цикл: поиск, рассылка запросов, чтение почты, напоминания, уведомления."""
from __future__ import annotations

import asyncio
import logging
import threading

from sqlalchemy import select

from . import agent, notify
from .channels import ChannelError, fetch_new_emails
from .config import settings
from .db import SessionLocal
from .llm import BudgetExceeded, LLMError, ProviderError, get_llm, llm_configured
from .models import Campaign, User
from .search import configured_providers
from .search.website import enrich

log = logging.getLogger(__name__)
_budget_warned = False
_lock = threading.Lock()


def tick(*, contacts_only: bool = False) -> None:
    """Один шаг агента. Два шага одновременно не идут (иначе возможна двойная отправка)."""
    if not _lock.acquire(blocking=False):
        return
    try:
        _tick(contacts_only)
    finally:
        _lock.release()


def _tick(contacts_only: bool = False) -> None:
    global _budget_warned
    with SessionLocal() as s:
        # A manual directory lookup never starts unrelated paid jobs or consumes MAX messages.
        pending = select(Campaign).where(Campaign.status == "searching", Campaign.contacts_only.is_(True))
        for c in s.scalars(pending).all():
            cid = c.id
            try:
                agent.run_search(s, c, None, configured_providers(contacts_only=True), enrich)
            except Exception:
                s.rollback()
                log.exception("Ошибка поиска контактов %s", cid)
                c = s.get(Campaign, cid)
                if c is not None:
                    c.status = "done"
                    c.search_note = "Не удалось завершить поиск. Проверьте подключение и повторите запрос."
                    s.commit()
        if contacts_only or not llm_configured():
            return
        notify.link_chats(s)
        llm = get_llm()
        try:
            for c in s.scalars(select(Campaign).where(Campaign.status == "searching", Campaign.contacts_only.is_(False))).all():
                try:
                    agent.run_search(s, c, llm, configured_providers(), enrich)
                except LLMError as exc:
                    s.rollback()
                    c.status = "paused"
                    reason = str(exc) if isinstance(exc, (ProviderError, BudgetExceeded)) else (
                        "Не удалось получить ответ ИИ. Проверьте подключение и баланс.")
                    c.search_note = reason + " Нажмите «Искать ещё» для повтора или создайте поиск без ИИ."
                    agent.add_event(s, c.user_id, "error", c.search_note, c.id)
                    s.commit()
                except Exception:
                    # Anything else must not leave the search "searching" forever without a word.
                    s.rollback()
                    log.exception("Ошибка поиска %s", c.id)
                    c.status = "paused"
                    c.search_note = ("Поиск не завершился из-за ошибки программы. Нажмите «Искать ещё» для повтора "
                                     "или создайте поиск без ИИ.")
                    agent.add_event(s, c.user_id, "error", c.search_note, c.id)
                    s.commit()
            for c in s.scalars(select(Campaign).where(Campaign.status == "active", Campaign.contacts_only.is_(False))).all():
                agent.outreach(s, c, llm)
                agent.followups(s, c, llm)
            for user in s.scalars(select(User).where(User.max_gw_instance != "")).all():
                try:
                    agent.process_max(s, user, llm)
                except ChannelError as exc:
                    log.warning("max %s: %s", user.id, exc)
            for user in s.scalars(select(User).where(User.imap_host != "")).all():
                try:
                    agent.process_mail(s, user, llm, fetch_new_emails)
                except ChannelError as exc:
                    log.warning("почта %s: %s", user.id, exc)
            _budget_warned = False
        except BudgetExceeded as exc:
            if not _budget_warned:
                for user in s.scalars(select(User)).all():
                    agent.add_event(s, user.id, "error", f"{exc}. Агент на паузе до следующего месяца.")
                s.commit()
                _budget_warned = True
        except LLMError as exc:
            log.warning("ИИ: %s", exc)
            s.rollback()
        notify.flush(s)


async def run_forever() -> None:
    while True:
        try:
            await asyncio.to_thread(tick)
        except Exception:  # цикл не должен умирать
            log.exception("ошибка фонового цикла")
        await asyncio.sleep(settings.worker_interval_sec)
