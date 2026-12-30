"""Веб-приложение: API + PWA (открывается в Safari и сохраняется на экран «Домой»)."""
from __future__ import annotations

import asyncio
import logging
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from starlette.middleware.sessions import SessionMiddleware

from . import agent, persona, prompts
from .channels import ChannelError, check_mail, mail_configured, manual_links
from .config import settings
from .db import SessionLocal, init_db
from .maxgate import gateway_configured, gateway_for
from .llm import LLMError, get_llm, llm_configured, month_spent_rub
from .models import (
    AGREED, DECLINED, FOUND, NEGOTIATING, REPLIED, SUPPLIER_STATUSES,
    Campaign, Event, Message, Supplier, User, now,
)
from .search import Candidate, configured_providers
from .security import encrypt, hash_password, verify_password

log = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    task = None
    if settings.worker_enabled:
        from .worker import run_forever

        task = asyncio.create_task(run_forever())
    yield
    if task:
        task.cancel()


app = FastAPI(title="Поиск поставщиков и покупателей", lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, max_age=60 * 60 * 24 * 90,
                   same_site="lax", https_only=settings.base_url.startswith("https"))


# ---------------------------------------------------------------- база и вход

def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


def current_user(request: Request, s=Depends(db)) -> User:
    uid = request.session.get("uid")
    user = s.get(User, uid) if uid else None
    if user and getattr(app.state, "desktop", False) and request.session.get("account") != user.created_at.isoformat():
        user = None
    if not user:
        raise HTTPException(401, "Нужно войти")
    return user


def kick_worker(contacts_only: bool = False) -> None:
    """Запускает шаг агента сразу, не дожидаясь минуты."""
    if settings.worker_enabled:
        from .worker import tick

        try:
            tick(contacts_only=contacts_only)
        except Exception:
            log.exception("kick_worker")


class RegisterIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=6, max_length=200)
    company_name: str = ""
    role: str = "buyer"
    consent: bool = False


class LoginIn(BaseModel):
    email: str
    password: str


@app.post("/api/register")
def register(data: RegisterIn, request: Request, s=Depends(db)):
    if getattr(app.state, "desktop", False) and len(data.password) < 10:
        raise HTTPException(400, "Выберите пароль длиной от 10 символов")
    if not data.consent:
        raise HTTPException(400, "Нужно согласиться с правилами использования")
    email = data.email.strip().lower()
    if "@" not in email:
        raise HTTPException(400, "Неверная почта")
    if s.scalar(select(User).where(User.email == email)):
        raise HTTPException(400, "Такой пользователь уже есть")
    user = User(email=email, password_hash=hash_password(data.password), company_name=data.company_name.strip(),
                role=data.role if data.role in ("buyer", "supplier", "both") else "buyer")
    s.add(user)
    s.commit()
    request.session["uid"] = user.id
    if getattr(app.state, "desktop", False):
        request.session["account"] = user.created_at.isoformat()
    return me_out(user)


@app.post("/api/login")
def login(data: LoginIn, request: Request, s=Depends(db)):
    user = s.scalar(select(User).where(User.email == data.email.strip().lower()))
    if not user or not verify_password(data.password, user.password_hash):
        raise HTTPException(400, "Неверная почта или пароль")
    request.session["uid"] = user.id
    if getattr(app.state, "desktop", False):
        request.session["account"] = user.created_at.isoformat()
    return me_out(user)


@app.post("/api/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


# ---------------------------------------------------------------- профиль и настройки

def me_out(u: User) -> dict:
    return {
        "id": u.id, "email": u.email, "company_name": u.company_name, "contact_name": u.contact_name,
        "contact_phone": u.contact_phone, "role": u.role, "daily_limit": u.daily_limit,
        "smtp_host": u.smtp_host, "smtp_port": u.smtp_port, "imap_host": u.imap_host, "imap_port": u.imap_port,
        "mail_login": u.mail_login, "mail_connected": mail_configured(u), "telegram_connected": bool(u.tg_chat_id),
        "max_connected": bool(u.max_user_id), "preferred_channel": u.preferred_channel,
        "max_auto": gateway_configured(u), "max_gw_instance": u.max_gw_instance, "max_gw_host": u.max_gw_host,
        "persona": persona_out(u),
    }


def persona_out(u: User) -> dict:
    return {
        "style": u.persona_style, "name": u.persona_name, "position": u.persona_position,
        "intro": u.persona_intro, "signature": u.persona_signature, "is_set": u.persona_set,
        "preview": {"buy": persona.preview(u, "buy"), "sell": persona.preview(u, "sell")},
    }


@app.get("/api/me")
def me(user: User = Depends(current_user)):
    return me_out(user)


class ProfileIn(BaseModel):
    company_name: str | None = None
    contact_name: str | None = None
    contact_phone: str | None = None
    role: str | None = None
    daily_limit: int | None = Field(default=None, ge=1, le=100)
    smtp_host: str | None = None
    smtp_port: int | None = None
    imap_host: str | None = None
    imap_port: int | None = None
    mail_login: str | None = None
    mail_password: str | None = None
    max_gw_instance: str | None = None
    max_gw_token: str | None = None
    max_gw_host: str | None = None
    preferred_channel: str | None = None


class PersonaIn(BaseModel):
    style: str = "ai"
    name: str = Field(default="", max_length=255)
    position: str = Field(default="", max_length=255)
    intro: str = Field(default="", max_length=500)
    signature: str = Field(default="", max_length=1000)


@app.put("/api/me/persona")
def update_persona(data: PersonaIn, user: User = Depends(current_user), s=Depends(db)):
    """Экран «Как представляться»: от чьего имени пишет ИИ и какая подпись."""
    if data.style not in persona.STYLES:
        raise HTTPException(400, "Неизвестный вариант")
    if data.style == "employee" and not (data.name.strip() or user.contact_name):
        raise HTTPException(400, "Укажите имя, от которого писать")
    if data.style == "custom" and not data.intro.strip():
        raise HTTPException(400, "Напишите, как представляться")
    user.persona_style = data.style
    user.persona_name = data.name.strip()
    user.persona_position = data.position.strip()
    user.persona_intro = data.intro.strip()
    user.persona_signature = data.signature.strip()
    user.persona_set = True
    s.commit()
    return me_out(user)


@app.post("/api/me/persona/preview")
def preview_persona(data: PersonaIn, user: User = Depends(current_user)):
    """Предпросмотр без сохранения."""
    draft = User(company_name=user.company_name, contact_name=user.contact_name, contact_phone=user.contact_phone,
                 persona_style=data.style if data.style in persona.STYLES else "ai", persona_name=data.name,
                 persona_position=data.position, persona_intro=data.intro, persona_signature=data.signature)
    return {"buy": persona.preview(draft, "buy"), "sell": persona.preview(draft, "sell")}


@app.put("/api/me")
def update_me(data: ProfileIn, user: User = Depends(current_user), s=Depends(db)):
    if getattr(app.state, "desktop", False):
        if any((data.smtp_host, data.imap_host, data.mail_password, data.mail_login, data.preferred_channel == "email")):
            raise HTTPException(400, "На этом ноутбуке почта отключена")
        if data.max_gw_host and data.max_gw_host.rstrip("/") != "https://api.green-api.com/v3":
            raise HTTPException(400, "Разрешён только адрес GREEN-API")
        if data.max_gw_instance and not (data.max_gw_instance.isascii() and data.max_gw_instance.isdigit()):
            raise HTTPException(400, "ID инстанса должен состоять из цифр")
    for field in ("company_name", "contact_name", "contact_phone", "daily_limit", "smtp_host", "smtp_port",
                  "imap_host", "imap_port", "mail_login"):
        value = getattr(data, field)
        if value is not None:
            setattr(user, field, value.strip() if isinstance(value, str) else value)
    if data.role in ("buyer", "supplier", "both"):
        user.role = data.role
    if data.max_gw_instance is not None:
        user.max_gw_instance = data.max_gw_instance.strip()
        if not user.max_gw_instance:
            user.max_gw_token_enc = ""  # отключить MAX
    if data.max_gw_token:
        user.max_gw_token_enc = encrypt(data.max_gw_token.strip())
    if data.max_gw_host is not None:
        user.max_gw_host = data.max_gw_host.strip()
    if data.preferred_channel in ("max", "email"):
        user.preferred_channel = data.preferred_channel
    if data.mail_password:
        user.mail_password_enc = encrypt(data.mail_password)
    s.commit()
    return me_out(user)


@app.post("/api/me/check-max")
def me_check_max(user: User = Depends(current_user)):
    try:
        state = gateway_for(user).state()
    except ChannelError as exc:
        raise HTTPException(400, str(exc))
    if state != "authorized":
        raise HTTPException(400, f"Аккаунт MAX не авторизован в GREEN-API (состояние: {state or 'неизвестно'}). "
                                 "Войдите по SMS-коду в личном кабинете GREEN-API.")
    return {"ok": True, "state": state}


@app.post("/api/me/check-mail")
def me_check_mail(user: User = Depends(current_user)):
    if not mail_configured(user):
        raise HTTPException(400, "Заполните настройки почты")
    try:
        check_mail(user)
    except ChannelError as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True}


@app.post("/api/me/notify-link")
def notify_link(user: User = Depends(current_user), s=Depends(db)):
    """Ссылки на ботов уведомлений с одноразовым кодом привязки."""
    links = {}
    user.tg_link_code = secrets.token_urlsafe(12)
    if settings.max_bot_token and settings.max_bot_username:
        links["max"] = f"https://max.ru/{settings.max_bot_username}?start={user.tg_link_code}"
    if settings.telegram_bot_token and settings.telegram_bot_username:
        links["telegram"] = f"https://t.me/{settings.telegram_bot_username}?start={user.tg_link_code}"
    if not links:
        raise HTTPException(400, "Бот для уведомлений не настроен администратором")
    s.commit()
    return {**links, "code": user.tg_link_code}


@app.delete("/api/me")
def delete_me(request: Request, user: User = Depends(current_user), s=Depends(db)):
    """Удаление аккаунта и всех данных (в т. ч. найденных контактов)."""
    s.query(Event).filter(Event.user_id == user.id).delete()
    from .models import Blocklist, DesktopKeys

    s.query(DesktopKeys).filter_by(user_id=user.id).delete()

    s.query(Blocklist).filter(Blocklist.user_id == user.id).delete()
    s.delete(user)
    s.commit()
    request.session.clear()
    return {"ok": True}


@app.get("/api/meta")
def meta(request: Request):
    desktop = getattr(app.state, "desktop", False)
    return {
        "desktop": desktop,
        "local": desktop and request.headers.get("host", "").startswith("127.0.0.1:"),
        "modes": prompts.MODES,
        "autonomy": {k: {"name": v["name"], "short": v["short"]} for k, v in prompts.AUTONOMY_LEVELS.items()},
        "statuses": SUPPLIER_STATUSES,
        "search_configured": bool(configured_providers()),
        "llm_configured": llm_configured(),
        "dadata_configured": bool(settings.dadata_api_key),
        "telegram_configured": bool(settings.telegram_bot_token and settings.telegram_bot_username),
        "max_configured": bool(settings.max_bot_token and settings.max_bot_username),
        "persona_styles": persona.STYLES,
        "sell_daily_limit": settings.sell_daily_limit,
        "max_daily_limit": settings.max_daily_limit,
    }


# ---------------------------------------------------------------- сводка

def supplier_brief(sup: Supplier) -> dict:
    return {
        "id": sup.id, "campaign_id": sup.campaign_id, "name": sup.name, "status": sup.status,
        "relevance": sup.relevance, "offer": sup.offer or {}, "summary": sup.summary,
        "needs_human": sup.needs_human, "human_reason": sup.human_reason, "address": sup.address,
        "has_email": bool(sup.email), "has_phone": bool(sup.phone or sup.whatsapp),
        "last_activity": sup.last_activity.isoformat() + "Z",
        "pending_drafts": sum(1 for m in sup.messages if m.status == "draft"),
    }


@app.get("/api/dashboard")
def dashboard(user: User = Depends(current_user), s=Depends(db)):
    camp_ids = [c.id for c in user.campaigns]
    counts = dict(s.execute(
        select(Supplier.status, func.count()).where(Supplier.campaign_id.in_(camp_ids)).group_by(Supplier.status)
    ).all()) if camp_ids else {}
    attention = s.scalars(select(Supplier).where(Supplier.campaign_id.in_(camp_ids), Supplier.needs_human.is_(True))
                          .order_by(Supplier.last_activity.desc()).limit(30)).all() if camp_ids else []
    drafts = s.scalars(select(Message).join(Supplier)
                       .where(Supplier.campaign_id.in_(camp_ids), Message.status == "draft")
                       .order_by(Message.id.desc()).limit(50)).all() if camp_ids else []
    events = s.scalars(select(Event).where(Event.user_id == user.id).order_by(Event.id.desc()).limit(30)).all()
    return {
        "counts": counts,
        "campaigns": [campaign_brief(c) for c in sorted(user.campaigns, key=lambda c: -c.id)],
        "attention": [supplier_brief(x) for x in attention],
        "drafts": [{"message_id": m.id, "supplier_id": m.supplier_id, "supplier": m.supplier.name,
                    "kind": m.kind, "channel": m.channel} for m in drafts],
        "events": [{"id": e.id, "kind": e.kind, "text": e.text, "supplier_id": e.supplier_id,
                    "campaign_id": e.campaign_id, "at": e.created_at.isoformat() + "Z"} for e in events],
        "sent_today": agent.first_messages_today(s, user.id),
        "daily_limit": user.daily_limit,
        "ai_spent_month_rub": round(month_spent_rub(s), 2),
        "ai_budget_rub": settings.llm_monthly_budget_rub,
    }


# ---------------------------------------------------------------- кампании

class CampaignIn(BaseModel):
    mode: str = "buy"
    contacts_only: bool = False
    product: str = Field(min_length=2, max_length=500)
    region: str = Field(min_length=2, max_length=255)
    audience: str = ""
    details: str = ""
    quantity: str = ""
    target_price: float | None = None
    limit_price: float | None = None
    price_unit: str = "₽ за шт."
    autonomy: int = Field(default=0, ge=0, le=3)


class CampaignPatch(BaseModel):
    status: str | None = None
    autonomy: int | None = Field(default=None, ge=0, le=3)
    details: str | None = None
    target_price: float | None = None
    limit_price: float | None = None


def campaign_brief(c: Campaign) -> dict:
    counts: dict[str, int] = {}
    for sup in c.suppliers:
        counts[sup.status] = counts.get(sup.status, 0) + 1
    return {
        "id": c.id, "mode": c.mode, "product": c.product, "region": c.region, "audience": c.audience,
        "details": c.details, "quantity": c.quantity, "target_price": c.target_price, "limit_price": c.limit_price,
        "price_unit": c.price_unit, "autonomy": c.autonomy, "status": c.status, "search_note": c.search_note,
        "contacts_only": c.contacts_only,
        "search_queries": c.search_queries or [], "counts": counts,
        "attention": sum(1 for x in c.suppliers if x.needs_human),
        "created_at": c.created_at.isoformat() + "Z",
    }


def own_campaign(cid: int, user: User, s) -> Campaign:
    c = s.get(Campaign, cid)
    if not c or c.user_id != user.id:
        raise HTTPException(404, "Не найдено")
    return c


@app.post("/api/campaigns")
def create_campaign(data: CampaignIn, bg: BackgroundTasks, user: User = Depends(current_user), s=Depends(db)):
    contacts_only = data.contacts_only or not llm_configured()
    if len(data.product.strip()) < 2 or len(data.region.strip()) < 2:
        raise HTTPException(400, "Укажите запрос и город или регион.")
    if data.mode not in prompts.MODES:
        raise HTTPException(400, "Неверный режим")
    c = Campaign(user_id=user.id, mode=data.mode, product=data.product.strip(), region=data.region.strip(),
                 audience=data.audience.strip(), details=data.details.strip(), quantity=data.quantity.strip(),
                 target_price=data.target_price, limit_price=data.limit_price, price_unit=data.price_unit.strip(),
                 contacts_only=contacts_only, autonomy=0 if contacts_only else data.autonomy, status="searching")
    s.add(c)
    s.commit()
    bg.add_task(kick_worker, contacts_only)
    return campaign_brief(c)


@app.get("/api/campaigns/{cid}")
def get_campaign(cid: int, user: User = Depends(current_user), s=Depends(db)):
    c = own_campaign(cid, user, s)
    order = {AGREED: 0, NEGOTIATING: 1, REPLIED: 2}
    sups = sorted(c.suppliers, key=lambda x: (not x.needs_human, order.get(x.status, 5), -x.relevance))
    rows = [supplier_brief(x) for x in sups]
    if c.contacts_only:
        for row, sup in zip(rows, sups):
            row.update(phone=sup.phone, email=sup.email, website=sup.website, telegram=sup.telegram,
                       whatsapp=sup.whatsapp, source=sup.source, source_url=sup.source_url)
    return {**campaign_brief(c), "suppliers": rows}


@app.patch("/api/campaigns/{cid}")
def patch_campaign(cid: int, data: CampaignPatch, bg: BackgroundTasks, user: User = Depends(current_user),
                   s=Depends(db)):
    c = own_campaign(cid, user, s)
    if c.contacts_only and (data.autonomy or data.status in ("active", "paused")):
        raise HTTPException(400, "Для переписки создайте новый поиск с ИИ.")
    if data.status in ("active", "paused", "done"):
        c.status = data.status
    if data.status == "searching":  # искать ещё
        c.status = "searching"
        bg.add_task(kick_worker, c.contacts_only)
    for f in ("autonomy", "details", "target_price", "limit_price"):
        v = getattr(data, f)
        if v is not None:
            setattr(c, f, v)
    s.commit()
    return campaign_brief(c)


@app.delete("/api/campaigns/{cid}")
def delete_campaign(cid: int, user: User = Depends(current_user), s=Depends(db)):
    c = own_campaign(cid, user, s)
    s.query(Event).filter(Event.campaign_id == c.id).delete()
    s.delete(c)
    s.commit()
    return {"ok": True}


class SupplierIn(BaseModel):
    name: str = Field(min_length=1, max_length=500)
    email: str = ""
    phone: str = ""
    website: str = ""
    telegram: str = ""
    note: str = ""


@app.post("/api/campaigns/{cid}/suppliers")
def add_supplier(cid: int, data: SupplierIn, bg: BackgroundTasks, user: User = Depends(current_user),
                 s=Depends(db)):
    c = own_campaign(cid, user, s)
    sup = Supplier(campaign_id=c.id, name=data.name.strip(), email=data.email.strip().lower(),
                   phone=data.phone.strip(), website=data.website.strip(), telegram=data.telegram.strip(),
                   about=data.note.strip(), source="manual", relevance=100, status=FOUND)
    c.suppliers.append(sup)
    s.flush()
    if agent.is_blocked(s, user.id, sup):
        sup.status = DECLINED
        sup.summary = "Ранее просил не писать"
    s.commit()
    if not c.contacts_only:
        bg.add_task(kick_worker)
    return supplier_brief(sup)


class BulkIn(BaseModel):
    text: str = Field(min_length=1, max_length=50_000)


@app.post("/api/campaigns/{cid}/suppliers/bulk")
def add_suppliers_bulk(cid: int, data: BulkIn, bg: BackgroundTasks, user: User = Depends(current_user),
                       s=Depends(db)):
    """Список компаний, вставленный пользователем: строка — компания."""
    from .search.bulk import parse_bulk

    c = own_campaign(cid, user, s)
    seen = {agent._dedup_key(Candidate(name=x.name, website=x.website, phone=x.phone)) for x in c.suppliers}
    added = skipped = 0
    for cand in parse_bulk(data.text):
        key = agent._dedup_key(cand)
        if key in seen:
            skipped += 1
            continue
        seen.add(key)
        sup = Supplier(campaign_id=c.id, name=cand.name, email=cand.email, phone=cand.phone,
                       website=cand.website, telegram=cand.telegram, source="manual", relevance=100, status=FOUND)
        c.suppliers.append(sup)
        s.flush()
        if agent.is_blocked(s, user.id, sup):
            sup.status = DECLINED
            sup.summary = "Ранее просил не писать"
        added += 1
    s.commit()
    if added and not c.contacts_only:
        bg.add_task(kick_worker)
    return {"added": added, "skipped": skipped}


# ---------------------------------------------------------------- собеседник и переписка

def own_supplier(sid: int, user: User, s) -> Supplier:
    sup = s.get(Supplier, sid)
    if not sup or sup.campaign.user_id != user.id:
        raise HTTPException(404, "Не найдено")
    return sup


def message_out(m: Message, sup: Supplier) -> dict:
    d = {"id": m.id, "direction": m.direction, "channel": m.channel, "kind": m.kind, "subject": m.subject,
         "body": m.body, "status": m.status, "error": m.error, "at": m.created_at.isoformat() + "Z"}
    if m.direction == "out" and m.channel in agent.MANUAL_CHANNELS:
        d["links"] = manual_links(sup.phone, sup.whatsapp, sup.telegram, m.body)
        if agent.has_mobile(sup):
            d["links"]["max"] = "https://max.ru/"
            d["max_phone"] = agent.mobile_number(sup)
        if sup.email:
            from urllib.parse import quote

            d["links"]["email"] = f"mailto:{sup.email}?subject={quote(m.subject)}&body={quote(m.body)}"
    return d


@app.get("/api/suppliers/{sid}")
def get_supplier(sid: int, user: User = Depends(current_user), s=Depends(db)):
    sup = own_supplier(sid, user, s)
    return {
        **supplier_brief(sup),
        "campaign": {"id": sup.campaign.id, "product": sup.campaign.product, "mode": sup.campaign.mode,
                     "contacts_only": sup.campaign.contacts_only},
        "email": sup.email, "phone": sup.phone, "website": sup.website, "telegram": sup.telegram,
        "whatsapp": sup.whatsapp, "categories": sup.categories, "source": sup.source, "source_url": sup.source_url,
        "relevance_reason": sup.relevance_reason,
        "messages": [message_out(m, sup) for m in sup.messages],
    }


def require_messaging(sup: Supplier) -> None:
    if sup.campaign.contacts_only:
        raise HTTPException(400, "В режиме «Без ИИ» доступен только сбор контактов.")


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


@app.post("/api/suppliers/{sid}/incoming")
def paste_incoming(sid: int, data: TextIn, user: User = Depends(current_user), s=Depends(db)):
    """Пользователь вставляет ответ из WhatsApp/Telegram — ИИ разбирает его так же, как письмо."""
    sup = own_supplier(sid, user, s)
    require_messaging(sup)
    if not llm_configured():
        raise HTTPException(400, "ИИ не настроен")
    try:
        last_out = next((m for m in reversed(sup.messages) if m.direction == "out"), None)
        channel = last_out.channel if last_out and last_out.channel in agent.MANUAL_CHANNELS else "manual"
        agent.handle_incoming(s, sup, data.text.strip(), get_llm(), channel=channel)
    except LLMError as exc:
        raise HTTPException(503, str(exc))
    return get_supplier(sid, user, s)


@app.post("/api/suppliers/{sid}/send")
def send_own(sid: int, data: TextIn, user: User = Depends(current_user), s=Depends(db)):
    """Пользователь пишет сам. Почтой — отправляем; иначе — черновик со ссылками «отправить»."""
    sup = own_supplier(sid, user, s)
    require_messaging(sup)
    if sup.status == DECLINED or agent.is_blocked(s, user.id, sup):
        raise HTTPException(400, "Собеседник просил не писать")
    channel = agent.preferred_channel(user, sup) or "manual"
    subj = next((m.subject for m in sup.messages if m.subject), sup.campaign.product)
    msg = Message(direction="out", channel=channel, kind="first" if not sup.messages else "reply",
                  subject=subj if subj.startswith("Re:") or not sup.messages else "Re: " + subj,
                  body=data.text.strip(), status="draft")
    sup.messages.append(msg)
    s.flush()
    if channel == "email":
        agent.deliver(s, msg)
    sup.needs_human = False
    s.commit()
    return get_supplier(sid, user, s)


class ApproveIn(BaseModel):
    body: str | None = None
    channel: str | None = None  # каким способом отправлено/отправить


@app.post("/api/messages/{mid}/approve")
def approve_message(mid: int, data: ApproveIn, user: User = Depends(current_user), s=Depends(db)):
    m = s.get(Message, mid)
    if not m or m.supplier.campaign.user_id != user.id or m.direction != "out":
        raise HTTPException(404, "Не найдено")
    require_messaging(m.supplier)
    if m.status not in ("draft", "failed"):
        raise HTTPException(400, "Сообщение уже обработано")
    if data.body:
        m.body = data.body.strip()
    if data.channel in ("email", "max", "manual"):
        if data.channel == "email" and not (m.supplier.email and mail_configured(user)):
            raise HTTPException(400, "Почта не подключена или у компании нет почты")
        if data.channel == "max" and not (gateway_configured(user) and agent.has_mobile(m.supplier)):
            raise HTTPException(400, "MAX не подключён или у компании нет мобильного номера")
        m.channel = data.channel
    ok = agent.deliver(s, m)
    m.supplier.needs_human = False if ok else m.supplier.needs_human
    s.commit()
    if not ok:
        if m.status == "draft" and m.supplier.no_max:
            raise HTTPException(400, "У этого номера нет MAX — отправьте сами через WhatsApp или почту")
        raise HTTPException(400, m.error or "Не удалось отправить")
    return get_supplier(m.supplier_id, user, s)


@app.post("/api/messages/{mid}/cancel")
def cancel_message(mid: int, user: User = Depends(current_user), s=Depends(db)):
    m = s.get(Message, mid)
    if not m or m.supplier.campaign.user_id != user.id:
        raise HTTPException(404, "Не найдено")
    if m.status in ("draft", "failed"):
        m.status = "cancelled"
        s.commit()
    return get_supplier(m.supplier_id, user, s)


class ResolveIn(BaseModel):
    status: str | None = None  # agreed | declined | negotiating | replied
    note: str = ""


@app.post("/api/suppliers/{sid}/resolve")
def resolve(sid: int, data: ResolveIn, user: User = Depends(current_user), s=Depends(db)):
    sup = own_supplier(sid, user, s)
    require_messaging(sup)
    if data.status in (AGREED, DECLINED, NEGOTIATING, REPLIED):
        sup.status = data.status
    if data.note:
        sup.summary = (sup.summary + "\n" if sup.summary else "") + data.note.strip()
    sup.needs_human = False
    sup.human_reason = ""
    sup.last_activity = now()
    s.commit()
    return get_supplier(sid, user, s)


@app.post("/api/suppliers/{sid}/optout")
def optout(sid: int, user: User = Depends(current_user), s=Depends(db)):
    sup = own_supplier(sid, user, s)
    agent._opt_out(s, sup)
    return get_supplier(sid, user, s)


@app.delete("/api/suppliers/{sid}")
def delete_supplier(sid: int, user: User = Depends(current_user), s=Depends(db)):
    """Удалить данные о компании (например, по её запросу)."""
    sup = own_supplier(sid, user, s)
    s.query(Event).filter(Event.supplier_id == sup.id).delete()
    s.delete(sup)
    s.commit()
    return {"ok": True}


# ---------------------------------------------------------------- страницы

@app.exception_handler(HTTPException)
async def http_error(_: Request, exc: HTTPException):
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    return FileResponse(STATIC / "sw.js", media_type="application/javascript")


@app.get("/privacy")
def privacy():
    if getattr(app.state, "desktop", False):
        from fastapi.responses import HTMLResponse
        from html import escape
        path = Path("data/operator.txt")
        info = path.read_text(encoding="utf-8") if path.exists() else ""
        html = (STATIC / "privacy.html").read_text(encoding="utf-8")
        if info:
            html = html.replace("[Название, ИНН, адрес, почта для обращений по персональным данным — заполнить перед запуском]", escape(info))
            html = html.replace("Шаблон. Перед запуском владелец сервиса указывает свои реквизиты и сверяет текст с юристом.", "Условия частного доступа с ноутбука.")
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})
    return FileResponse(STATIC / "privacy.html")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
