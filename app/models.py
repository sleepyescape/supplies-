"""Таблицы базы данных."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    company_name: Mapped[str] = mapped_column(String(255), default="")
    contact_name: Mapped[str] = mapped_column(String(255), default="")
    contact_phone: Mapped[str] = mapped_column(String(64), default="")
    # buyer — ищу поставщиков, supplier — я поставщик, ищу покупателей, both — и то и другое
    role: Mapped[str] = mapped_column(String(16), default="buyer")
    # Почта для переписки с поставщиками; пароль хранится зашифрованным.
    smtp_host: Mapped[str] = mapped_column(String(255), default="")
    smtp_port: Mapped[int] = mapped_column(Integer, default=465)
    imap_host: Mapped[str] = mapped_column(String(255), default="")
    imap_port: Mapped[int] = mapped_column(Integer, default=993)
    mail_login: Mapped[str] = mapped_column(String(255), default="")
    mail_password_enc: Mapped[str] = mapped_column(Text, default="")
    daily_limit: Mapped[int] = mapped_column(Integer, default=25)
    # Куда писать в первую очередь: max | email
    preferred_channel: Mapped[str] = mapped_column(String(16), default="max")
    # Как ИИ представляется (см. persona.py)
    persona_style: Mapped[str] = mapped_column(String(16), default="ai")
    persona_name: Mapped[str] = mapped_column(String(255), default="")
    persona_position: Mapped[str] = mapped_column(String(255), default="")
    persona_intro: Mapped[str] = mapped_column(Text, default="")
    persona_signature: Mapped[str] = mapped_column(Text, default="")
    persona_set: Mapped[bool] = mapped_column(Boolean, default=False)
    # MAX со своего номера через шлюз GREEN-API (автоотправка); токен зашифрован
    max_gw_instance: Mapped[str] = mapped_column(String(64), default="")
    max_gw_token_enc: Mapped[str] = mapped_column(Text, default="")
    max_gw_host: Mapped[str] = mapped_column(String(255), default="")
    # Уведомления через бота MAX
    max_user_id: Mapped[str] = mapped_column(String(64), default="")
    tg_chat_id: Mapped[str] = mapped_column(String(64), default="")
    tg_link_code: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    campaigns: Mapped[list[Campaign]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Campaign(Base):
    """Кампания: поиск поставщиков (mode=buy) или покупателей (mode=sell)."""

    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    mode: Mapped[str] = mapped_column(String(8), default="buy")  # buy | sell
    product: Mapped[str] = mapped_column(String(500))
    audience: Mapped[str] = mapped_column(String(500), default="")  # каких компаний ищем
    details: Mapped[str] = mapped_column(Text, default="")
    region: Mapped[str] = mapped_column(String(255))
    quantity: Mapped[str] = mapped_column(String(255), default="")
    target_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    # buy: максимальная цена (выше нельзя); sell: минимальная цена (ниже нельзя)
    limit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    price_unit: Mapped[str] = mapped_column(String(64), default="₽ за шт.")
    autonomy: Mapped[int] = mapped_column(Integer, default=1)
    # Закрепляется при создании, в том числе после включения ИИ.
    contacts_only: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # draft → searching → active ⇄ paused → done
    status: Mapped[str] = mapped_column(String(32), default="searching")
    search_queries: Mapped[list] = mapped_column(JSON, default=list)
    search_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    user: Mapped[User] = relationship(back_populates="campaigns")
    suppliers: Mapped[list[Supplier]] = relationship(back_populates="campaign", cascade="all, delete-orphan")


# Статусы поставщика
FOUND = "found"            # найден, подходит
REJECTED = "rejected"      # найден, но не подходит по профилю
CONTACTED = "contacted"    # первое сообщение отправлено
REPLIED = "replied"        # ответил
NEGOTIATING = "negotiating"
AGREED = "agreed"
DECLINED = "declined"      # отказался или попросил не писать
NO_CONTACT = "no_contact"  # нет способа связаться

SUPPLIER_STATUSES = [FOUND, CONTACTED, REPLIED, NEGOTIATING, AGREED, DECLINED, REJECTED, NO_CONTACT]


class Supplier(Base):
    """Найденная компания-собеседник: поставщик (mode=buy) или покупатель (mode=sell)."""

    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"), index=True)
    name: Mapped[str] = mapped_column(String(500))
    address: Mapped[str] = mapped_column(String(500), default="")
    phone: Mapped[str] = mapped_column(String(64), default="")
    email: Mapped[str] = mapped_column(String(255), default="", index=True)
    website: Mapped[str] = mapped_column(String(500), default="")
    telegram: Mapped[str] = mapped_column(String(255), default="")
    whatsapp: Mapped[str] = mapped_column(String(64), default="")
    max_chat_id: Mapped[str] = mapped_column(String(64), default="", index=True)
    no_max: Mapped[bool] = mapped_column(Boolean, default=False)  # проверили: MAX на номере нет
    categories: Mapped[str] = mapped_column(String(500), default="")
    about: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(64), default="")
    source_url: Mapped[str] = mapped_column(String(500), default="")
    relevance: Mapped[int] = mapped_column(Integer, default=0)
    relevance_reason: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default=FOUND, index=True)
    offer: Mapped[dict] = mapped_column(JSON, default=dict)
    summary: Mapped[str] = mapped_column(Text, default="")
    needs_human: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    human_reason: Mapped[str] = mapped_column(Text, default="")
    followups_sent: Mapped[int] = mapped_column(Integer, default=0)
    last_activity: Mapped[datetime] = mapped_column(DateTime, default=now)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    campaign: Mapped[Campaign] = relationship(back_populates="suppliers")
    messages: Mapped[list[Message]] = relationship(
        back_populates="supplier", cascade="all, delete-orphan", order_by="Message.id"
    )


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), index=True)
    direction: Mapped[str] = mapped_column(String(8))  # out | in
    # email, max — отправляет сервис (почта / MAX через шлюз); manual — отправляет пользователь сам
    channel: Mapped[str] = mapped_column(String(32), default="email")
    kind: Mapped[str] = mapped_column(String(16), default="reply")  # first | followup | reply | incoming
    subject: Mapped[str] = mapped_column(String(500), default="")
    body: Mapped[str] = mapped_column(Text)
    # draft (ждёт подтверждения) | sent | received | failed | cancelled
    status: Mapped[str] = mapped_column(String(32), default="draft")
    error: Mapped[str] = mapped_column(Text, default="")
    external_id: Mapped[str] = mapped_column(String(500), default="", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    supplier: Mapped[Supplier] = relationship(back_populates="messages")


class Blocklist(Base):
    """Контакты, которые попросили больше не писать. Им не пишем ни в одной закупке."""

    __tablename__ = "blocklist"
    __table_args__ = (UniqueConstraint("user_id", "contact"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    contact: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Event(Base):
    """Лента событий и источник уведомлений."""

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("campaigns.id"), nullable=True)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(32))
    text: Mapped[str] = mapped_column(Text)
    notified: Mapped[bool] = mapped_column(Boolean, default=False)
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class LlmUsage(Base):
    __tablename__ = "llm_usage"

    id: Mapped[int] = mapped_column(primary_key=True)
    model: Mapped[str] = mapped_column(String(64))
    purpose: Mapped[str] = mapped_column(String(64), default="")
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class DesktopKeys(Base):
    """Отдельная таблица для единственного аккаунта на ноутбуке."""
    __tablename__ = "desktop_keys"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    proxy: Mapped[str] = mapped_column(Text, default="")
    dadata: Mapped[str] = mapped_column(Text, default="")
    budget: Mapped[int] = mapped_column(Integer, default=300)
