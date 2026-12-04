"""Уведомления владельцу в Telegram через официального бота (Bot API).

Пользователь открывает ссылку t.me/<бот>?start=<код> из настроек — бот запоминает его чат.
"""
from __future__ import annotations

import logging

import httpx
from sqlalchemy import select

from .config import settings
from .models import Event, User

log = logging.getLogger(__name__)
API = "https://api.telegram.org/bot{token}/{method}"

_offset = 0


def _call(method: str, **params) -> dict:
    resp = httpx.post(API.format(token=settings.telegram_bot_token, method=method), json=params, timeout=30)
    resp.raise_for_status()
    return resp.json()


def link_chats(session) -> None:
    """Привязывает чаты по команде /start <код>."""
    global _offset
    if not settings.telegram_bot_token:
        return
    try:
        data = _call("getUpdates", offset=_offset, timeout=0)
    except httpx.HTTPError as exc:
        log.warning("telegram getUpdates: %s", exc)
        return
    for upd in data.get("result", []):
        _offset = max(_offset, upd["update_id"] + 1)
        msg = upd.get("message") or {}
        text = (msg.get("text") or "").strip()
        if not text.startswith("/start "):
            continue
        code = text.split(" ", 1)[1].strip()
        user = session.scalar(select(User).where(User.tg_link_code == code)) if code else None
        if user:
            user.tg_chat_id = str(msg["chat"]["id"])
            user.tg_link_code = ""
            session.commit()
            send(user.tg_chat_id, "Готово! Сюда будут приходить новости о поставщиках.")


def send(chat_id: str, text: str) -> None:
    if not (settings.telegram_bot_token and chat_id):
        return
    try:
        _call("sendMessage", chat_id=chat_id, text=text, disable_web_page_preview=True)
    except httpx.HTTPError as exc:
        log.warning("telegram sendMessage: %s", exc)


# Какие события стоит присылать в Telegram
NOTIFY_KINDS = {"found", "offer", "needs_human", "agreed", "declined", "error", "approval"}


def flush(session) -> None:
    """Отправляет новые события, собирая их в одно сообщение на пользователя."""
    events = session.scalars(select(Event).where(Event.notified.is_(False)).order_by(Event.id)).all()
    by_user: dict[int, list[Event]] = {}
    for ev in events:
        ev.notified = True
        if ev.kind in NOTIFY_KINDS:
            by_user.setdefault(ev.user_id, []).append(ev)
    session.commit()
    for user_id, evs in by_user.items():
        user = session.get(User, user_id)
        if not user or not user.tg_chat_id:
            continue
        lines = [f"• {e.text}" for e in evs[:15]]
        if len(evs) > 15:
            lines.append(f"…и ещё {len(evs) - 15}")
        lines.append(f"\nОткрыть: {settings.base_url}")
        send(user.tg_chat_id, "\n".join(lines))
