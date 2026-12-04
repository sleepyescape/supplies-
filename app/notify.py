"""Уведомления владельцу аккаунта через официальных ботов MAX и Telegram.

Пользователь открывает ссылку из настроек (…?start=<код>) — бот запоминает, куда писать.
Боты пишут только тем, кто сам их запустил: это разрешено правилами обоих мессенджеров.
"""
from __future__ import annotations

import logging

import httpx
from sqlalchemy import select

from .config import settings
from .models import Event, User

log = logging.getLogger(__name__)
TG_API = "https://api.telegram.org/bot{token}/{method}"

_tg_offset = 0
_max_marker: int | None = None


# ---------------------------------------------------------------- Telegram

def _tg(method: str, **params) -> dict:
    resp = httpx.post(TG_API.format(token=settings.telegram_bot_token, method=method), json=params, timeout=30)
    resp.raise_for_status()
    return resp.json()


def tg_send(chat_id: str, text: str) -> None:
    if not (settings.telegram_bot_token and chat_id):
        return
    try:
        _tg("sendMessage", chat_id=chat_id, text=text, disable_web_page_preview=True)
    except httpx.HTTPError as exc:
        log.warning("telegram sendMessage: %s", exc)


def _tg_link(session) -> None:
    global _tg_offset
    try:
        data = _tg("getUpdates", offset=_tg_offset, timeout=0)
    except httpx.HTTPError as exc:
        log.warning("telegram getUpdates: %s", exc)
        return
    for upd in data.get("result", []):
        _tg_offset = max(_tg_offset, upd["update_id"] + 1)
        msg = upd.get("message") or {}
        text = (msg.get("text") or "").strip()
        if text.startswith("/start "):
            user = _user_by_code(session, text.split(" ", 1)[1])
            if user:
                user.tg_chat_id = str(msg["chat"]["id"])
                user.tg_link_code = ""
                session.commit()
                tg_send(user.tg_chat_id, "Готово! Сюда будут приходить новости о поставщиках и покупателях.")


# ---------------------------------------------------------------- MAX

def _max(method: str, path: str, params: dict | None = None, json: dict | None = None) -> dict:
    resp = httpx.request(method, settings.max_api_url.rstrip("/") + path, params=params, json=json,
                         headers={"Authorization": settings.max_bot_token}, timeout=30)
    resp.raise_for_status()
    return resp.json() if resp.content else {}


def max_send(user_id: str, text: str) -> None:
    if not (settings.max_bot_token and user_id):
        return
    try:
        _max("POST", "/messages", params={"user_id": user_id}, json={"text": text[:4000]})
    except httpx.HTTPError as exc:
        log.warning("max send: %s", exc)


def parse_max_link(update: dict) -> tuple[str, str] | None:
    """Из события MAX достаёт (user_id, код привязки): старт бота по ссылке или сообщение с кодом."""
    kind = update.get("update_type")
    if kind == "bot_started":
        uid = (update.get("user") or {}).get("user_id")
        code = (update.get("payload") or "").strip()
        return (str(uid), code) if uid and code else None
    if kind == "message_created":
        msg = update.get("message") or {}
        uid = (msg.get("sender") or {}).get("user_id")
        text = ((msg.get("body") or {}).get("text") or "").strip()
        code = text.split(" ", 1)[1] if text.startswith("/start ") else text
        return (str(uid), code.strip()) if uid and code else None
    return None


def _max_link(session) -> None:
    global _max_marker
    params: dict = {"timeout": 0, "types": "bot_started,message_created"}
    if _max_marker is not None:
        params["marker"] = _max_marker
    try:
        data = _max("GET", "/updates", params=params)
    except httpx.HTTPError as exc:
        log.warning("max updates: %s", exc)
        return
    if data.get("marker") is not None:
        _max_marker = data["marker"]
    for upd in data.get("updates", []):
        found = parse_max_link(upd)
        user = _user_by_code(session, found[1]) if found else None
        if user:
            user.max_user_id = found[0]
            user.tg_link_code = ""
            session.commit()
            max_send(user.max_user_id, "Готово! Сюда будут приходить новости о поставщиках и покупателях.")


# ---------------------------------------------------------------- общее

def _user_by_code(session, code: str) -> User | None:
    code = (code or "").strip()
    return session.scalar(select(User).where(User.tg_link_code == code)) if len(code) >= 8 else None


def link_chats(session) -> None:
    if settings.telegram_bot_token:
        _tg_link(session)
    if settings.max_bot_token:
        _max_link(session)


def send(user: User, text: str) -> None:
    max_send(user.max_user_id, text)
    tg_send(user.tg_chat_id, text)


# Какие события стоит присылать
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
        if not user or not (user.tg_chat_id or user.max_user_id):
            continue
        lines = [f"• {e.text}" for e in evs[:15]]
        if len(evs) > 15:
            lines.append(f"…и ещё {len(evs) - 15}")
        lines.append(f"\nОткрыть: {settings.base_url}")
        send(user, "\n".join(lines))
