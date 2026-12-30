"""Логика агента: поиск → первый запрос → разбор ответов → переговоры → передача человеку.

Всё, что касается законности и уровня самостоятельности, проверяется здесь, в коде,
а не только в инструкции для ИИ: даже если GPT ошибётся, лишнего не отправится.
"""
from __future__ import annotations

import json
import re
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Callable, Protocol

from sqlalchemy import func, select

from . import persona, prompts
from .channels import ChannelError, Incoming, mail_configured, send_email
from .compliance import human_reasons, is_opt_out, normalize_contact, normalize_phone, redact
from .config import settings
from .llm import LLM, LLMError
from .models import (
    AGREED, CONTACTED, DECLINED, FOUND, NEGOTIATING, NO_CONTACT, REJECTED, REPLIED,
    Blocklist, Campaign, Event, Message, Supplier, User, now,
)
from .maxgate import gateway_configured, gateway_for
from .search import Candidate, SearchProvider

log = logging.getLogger(__name__)


class Mailer(Protocol):
    def __call__(self, user: User, to: str, subject: str, body: str, in_reply_to: str = "") -> str: ...


# ---------------------------------------------------------------- общее

def add_event(s, user_id: int, kind: str, text: str, campaign_id: int | None = None,
              supplier_id: int | None = None) -> None:
    s.add(Event(user_id=user_id, kind=kind, text=text, campaign_id=campaign_id, supplier_id=supplier_id))


def signature(user: User, mode: str = "buy") -> str:
    return persona.signature(user, mode)


def system_prompt(base: str, user: User, mode: str) -> str:
    """Инструкция для ИИ + от чьего имени писать (выбор пользователя)."""
    return base + "\n\nОт чьего имени: " + persona.identity_rules(user, mode)


def contacts_of(sup: Supplier) -> list[str]:
    return [normalize_contact(x) for x in (sup.email, sup.phone, sup.whatsapp) if x]


def is_blocked(s, user_id: int, sup: Supplier) -> bool:
    contacts = [c for c in contacts_of(sup) if c]
    if not contacts:
        return False
    return bool(s.scalar(select(func.count()).select_from(Blocklist)
                         .where(Blocklist.user_id == user_id, Blocklist.contact.in_(contacts))))


def block(s, user_id: int, sup: Supplier) -> None:
    for c in contacts_of(sup):
        if c and not s.scalar(select(Blocklist).where(Blocklist.user_id == user_id, Blocklist.contact == c)):
            s.add(Blocklist(user_id=user_id, contact=c))


def first_messages_today(s, user_id: int, mode: str | None = None) -> int:
    start = now().replace(hour=0, minute=0, second=0, microsecond=0)
    q = (select(func.count()).select_from(Message).join(Supplier).join(Campaign)
         .where(Campaign.user_id == user_id, Message.kind == "first", Message.created_at >= start,
                Message.status != "cancelled"))
    if mode:
        q = q.where(Campaign.mode == mode)
    return s.scalar(q) or 0


def daily_left(s, user: User, mode: str) -> int:
    left = user.daily_limit - first_messages_today(s, user.id)
    if mode == "sell":
        left = min(left, settings.sell_daily_limit - first_messages_today(s, user.id, "sell"))
    return max(0, left)


MANUAL_CHANNELS = ("manual",)
AUTO_CHANNELS = ("email", "max")


def mobile_number(sup: Supplier) -> str:
    """Мобильный номер компании (+79…). MAX регистрируется по мобильному: городской туда не подходит."""
    for raw in (sup.whatsapp, sup.phone):
        digits = normalize_phone(raw.split("wa.me/")[-1] if raw and "wa.me/" in raw else raw or "")
        if len(digits) == 11 and digits.startswith("79"):
            return "+" + digits
    return ""


def has_mobile(sup: Supplier) -> bool:
    return bool(mobile_number(sup))


def preferred_channel(user: User, sup: Supplier) -> str | None:
    """email / max — отправит сервис сам; manual — подготовит текст, отправит пользователь
    (кнопки «Открыть MAX», WhatsApp, Telegram)."""
    can_email = bool(sup.email and mail_configured(user))
    mobile = has_mobile(sup) and not sup.no_max
    max_channel = "max" if gateway_configured(user) else "manual"
    if user.preferred_channel == "max" and mobile:
        return max_channel
    if can_email:
        return "email"
    if mobile:
        return max_channel
    if sup.phone or sup.whatsapp or sup.telegram or sup.email:
        return "manual"
    return None


def _msk_hour() -> int:
    return (now() + timedelta(hours=3)).hour


def in_work_hours() -> bool:
    try:
        start, end = (int(x) for x in settings.work_hours.split("-"))
    except ValueError:
        return True
    return start <= _msk_hour() < end


def max_first_ok(s, user: User) -> bool:
    """Можно ли сейчас начать новый диалог в MAX: рабочие часы, дневной потолок, пауза между сообщениями.
    Это защита от спама: так переписка выглядит и является обычной деловой, а не рассылкой."""
    if not in_work_hours():
        return False
    start = now().replace(hour=0, minute=0, second=0, microsecond=0)
    base = (select(Message).join(Supplier).join(Campaign)
            .where(Campaign.user_id == user.id, Message.kind == "first", Message.channel == "max",
                   Message.status == "sent"))
    today = s.scalar(select(func.count()).select_from(base.where(Message.sent_at >= start).subquery())) or 0
    if today >= settings.max_daily_limit:
        return False
    last = s.scalar(base.with_only_columns(func.max(Message.sent_at)))
    return not last or (now() - last).total_seconds() >= settings.max_min_gap_sec


# ---------------------------------------------------------------- поиск

def _dedup_key(c: Candidate) -> str:
    if c.website:
        host = c.website.lower().split("//")[-1].split("/")[0].removeprefix("www.")
        if host:
            return "w:" + host
    if c.phone:
        return "p:" + normalize_contact(c.phone)
    return "n:" + c.name.lower().strip()


def _finish_contacts(s, campaign: Campaign, count: int, good: int, errors: list[str]) -> int:
    campaign.status = "done"
    campaign.search_note = " ".join(dict.fromkeys(errors))[:2000]
    s.add(Event(user_id=campaign.user_id, campaign_id=campaign.id, kind="found", notified=True,
                text=f"«{campaign.product}» · Без ИИ. Новых компаний — {count}, с контактами — {good}."))
    s.commit()
    return good


SOURCE_NAMES = {"osm": "OpenStreetMap", "overpass": "OpenStreetMap (Overpass)", "dadata": "DaData",
                "yandex": "Яндекс", "2gis": "2ГИС"}
OSM_KEYS = {"shop", "amenity", "craft", "office", "industrial", "tourism"}


def osm_tags(raw) -> list[tuple[str, str]]:
    """key=value pairs from the model, checked: they go into a map query."""
    out: list[tuple[str, str]] = []
    for item in raw if isinstance(raw, list) else []:
        m = re.fullmatch(r"\s*([a-z]+)\s*=\s*([a-z0-9_]{2,40})\s*", item) if isinstance(item, str) else None
        if m and m.group(1) in OSM_KEYS and (m.group(1), m.group(2)) not in out:
            out.append((m.group(1), m.group(2)))
    return out[:4]


def _progress(s, campaign: Campaign, basic: bool, text: str) -> None:
    """Shows what the search is doing, so a long search doesn't look stuck. The status stays "searching"."""
    if basic:
        return
    campaign.search_note = text
    s.commit()


def run_search(s, campaign: Campaign, llm: LLM | None, providers: list[SearchProvider],
               enrich: Callable[[Candidate], Candidate] | None = None) -> int:
    """Ищет поставщиков, оценивает их и сохраняет. Возвращает число подходящих."""
    user = campaign.user
    basic = campaign.contacts_only
    if not providers and basic:
        return _finish_contacts(s, campaign, 0, 0, ["Нет доступных источников. Включите OpenStreetMap или добавьте ключ DaData."])
    if not providers:
        campaign.search_note = ("Поиск по картам не подключён: администратор должен указать ключ "
                                "YANDEX_MAPS_API_KEY или TWOGIS_API_KEY либо включить OSM_SEARCH. Поставщиков можно добавить вручную.")
        campaign.status = "active"
        add_event(s, user.id, "error", f"«{campaign.product}»: поиск по картам не подключён", campaign.id)
        s.commit()
        return 0

    _progress(s, campaign, basic, "Идёт поиск: составляю запросы…")
    if basic:
        # Without a model, search for the business itself, not the item it may buy.
        audience = campaign.audience.strip() if campaign.mode == "sell" else ""
        queries = [audience or campaign.product.strip()]
        brief = ""
    else:
        if llm is None:
            raise LLMError("Для этого поиска нужен ИИ.")
        brief = prompts.campaign_brief(campaign, user)
        plan = llm.json("search_queries", prompts.search_queries(campaign.mode), brief, fast=True)
        queries = plan.get("queries") or []
        queries = [q for q in queries if isinstance(q, str) and q.strip()][:6] or [campaign.product]
        tags = osm_tags(plan.get("osm_tags"))
    campaign.search_queries = queries
    if basic:
        tags = []

    existing = {_dedup_key(Candidate(name=x.name, website=x.website, phone=x.phone)) for x in campaign.suppliers}
    found: dict[str, Candidate] = {}
    errors: list[str] = []
    _progress(s, campaign, basic, "Ищу компании на картах и в реестрах…")
    counts: dict[str, int] = {}
    for provider in providers:
        # A map type (amenity=cafe) finds every such place in the city; free maps find almost nothing
        # by a product phrase. Overpass answers slowly (up to 25 s a request): two phrases are enough.
        jobs: list[Callable[[], list[Candidate]]] = []
        if hasattr(provider, "search_tag"):
            jobs += [lambda p=provider, t=t: p.search_tag(t[0], t[1], campaign.region, limit=40) for t in tags]
        jobs += [lambda p=provider, q=q: p.search(q, campaign.region, limit=20)
                 for q in (queries[:2] if provider.name == "overpass" else queries)]
        label = SOURCE_NAMES.get(provider.name, provider.name)
        counts.setdefault(label, 0)
        for job in jobs:
            try:
                for c in job():
                    counts[label] += 1
                    key = _dedup_key(c)
                    if key in existing:
                        continue
                    if basic and key in found:
                        prev = found[key]
                        for attr in ("email", "phone", "telegram", "whatsapp", "address"):
                            if not getattr(prev, attr):
                                setattr(prev, attr, getattr(c, attr))
                    else:
                        found.setdefault(key, c)
            except Exception:  # Keep transport errors, URLs and credentials out of the results.
                errors.append(f"Источник {label} не ответил. Повторите поиск позже.")
        if len(found) >= settings.max_suppliers_per_campaign:
            break
    candidates = list(found.values())[: settings.max_suppliers_per_campaign]

    if enrich and candidates:
        _progress(s, campaign, basic, f"Проверяю сайты найденных компаний: {len(candidates)}…")

        def contacts(c):
            try:
                return enrich(c)
            except Exception:
                return c  # keep the directory entry even when its website cannot be read

        with ThreadPoolExecutor(max_workers=4) as pool:
            candidates = list(pool.map(contacts, candidates))

    scores: dict[int, dict] = {}
    if not basic and candidates:
        _progress(s, campaign, basic, "ИИ оценивает найденные компании…")
    if not basic:
        for i in range(0, len(candidates), 15):
            batch = [
                {"id": i + j, "name": c.name, "categories": c.categories, "about": redact(c.about)[:400]}
                for j, c in enumerate(candidates[i:i + 15])
            ]
            try:
                res = llm.json("score", prompts.score(campaign.mode), brief + "\n\nОрганизации:\n" + json.dumps(batch, ensure_ascii=False),
                               fast=True)
                for item in res.get("items", []):
                    if isinstance(item, dict) and isinstance(item.get("id"), int):
                        scores[item["id"]] = item
            except LLMError as exc:
                errors.append(str(exc))

    good = 0
    for idx, c in enumerate(candidates):
        sc = scores.get(idx, {})
        score = 0 if basic else int(sc.get("score", 50) or 0)
        sup = Supplier(
            campaign_id=campaign.id, name=c.name[:500], address=c.address[:500], phone=c.phone[:64],
            email=c.email[:255], website=c.website[:500], telegram=c.telegram[:255], whatsapp=c.whatsapp[:64],
            categories=c.categories[:500], about=c.about[:3000], source=c.source, source_url=c.source_url[:500],
            relevance=score, relevance_reason=str(sc.get("reason", ""))[:1000],
        )
        if not basic and score < settings.relevance_threshold:
            sup.status = REJECTED
        elif not (c.email or c.phone or c.whatsapp or c.telegram):
            sup.status = NO_CONTACT
        else:
            good += 1
        campaign.suppliers.append(sup)
        s.flush()
        if sup.status == FOUND and is_blocked(s, user.id, sup):
            sup.status = DECLINED
            sup.summary = "Ранее просил не писать"
            good -= 1

    if basic:
        return _finish_contacts(s, campaign, len(candidates), good, errors)
    campaign.status = "active"
    summary = "Нашли: " + ", ".join(f"{k} — {v}" for k, v in counts.items()) + "."
    if not candidates:
        summary = ("Ничего не нашлось. " + summary + " Попробуйте короче описать товар или покупателей "
                   "(например, «кофейни»), проверьте город, или добавьте компании кнопкой «Вставить списком».")
    campaign.search_note = "; ".join(dict.fromkeys(errors + [summary]))[:2000]
    who = prompts.MODES[campaign.mode]["counterparties"]
    add_event(s, user.id, "found",
              f"«{campaign.product}»: найдено {len(candidates)}, подходят {good} ({who})", campaign.id)
    s.commit()
    return good


# ---------------------------------------------------------------- отправка

def deliver(s, msg: Message, mailer: Mailer = send_email) -> bool:
    """Отправляет сообщение (email). Ручные сообщения помечаются отправленными, когда пользователь нажал кнопку."""
    sup = msg.supplier
    if sup.campaign.contacts_only:
        return False
    user = sup.campaign.user
    if is_blocked(s, user.id, sup) or sup.status == DECLINED:
        msg.status = "cancelled"
        msg.error = "Поставщик просил не писать"
        s.commit()
        return False
    if msg.channel == "max":
        result = _deliver_max(s, msg, sup, user)
        if result is not None:
            return result
    if msg.channel == "manual":
        msg.status = "sent"
        msg.sent_at = now()
        _after_send(sup, msg)
        s.commit()
        return True
    prev = next((m for m in reversed(sup.messages) if m.external_id and m.id != msg.id), None)
    try:
        msg.external_id = mailer(user, sup.email, msg.subject or f"Re: {sup.campaign.product}", msg.body,
                                 prev.external_id if prev else "")
        msg.status = "sent"
        msg.sent_at = now()
        msg.error = ""
        _after_send(sup, msg)
        s.commit()
        return True
    except ChannelError as exc:
        msg.status = "failed"
        msg.error = str(exc)
        add_event(s, user.id, "error", f"{sup.name}: {exc}", sup.campaign_id, sup.id)
        s.commit()
        return False


def _deliver_max(s, msg: Message, sup: Supplier, user: User) -> bool | None:
    """Отправка в MAX через шлюз. None — у номера нет MAX, сообщение переведено на почту (отправить дальше)."""
    try:
        gw = gateway_for(user)
        if not sup.max_chat_id:
            chat_id = gw.check_account(mobile_number(sup).lstrip("+"))
            if not chat_id:
                sup.no_max = True
                if sup.email and mail_configured(user):
                    msg.channel = "email"
                    return None
                msg.channel = "manual"
                msg.status = "draft"
                add_event(s, user.id, "approval", f"{sup.name}: нет MAX на номере — отправьте сами",
                          sup.campaign_id, sup.id)
                s.commit()
                return False
            sup.max_chat_id = chat_id
        msg.external_id = gw.send(sup.max_chat_id, msg.body)
    except ChannelError as exc:
        msg.status = "failed"
        msg.error = str(exc)
        add_event(s, user.id, "error", f"{sup.name}: {exc}", sup.campaign_id, sup.id)
        s.commit()
        return False
    msg.status = "sent"
    msg.sent_at = now()
    msg.error = ""
    _after_send(sup, msg)
    s.commit()
    return True


def _after_send(sup: Supplier, msg: Message) -> None:
    sup.last_activity = now()
    if msg.kind == "first" and sup.status == FOUND:
        sup.status = CONTACTED
    if msg.kind == "followup":
        sup.followups_sent += 1


def outreach(s, campaign: Campaign, llm: LLM, mailer: Mailer = send_email) -> int:
    """Готовит/отправляет первые запросы с учётом дневного лимита. Возвращает число обработанных."""
    if campaign.contacts_only:
        return 0
    user = campaign.user
    left = daily_left(s, user, campaign.mode)
    done = 0
    brief = prompts.campaign_brief(campaign, user)
    for sup in sorted(campaign.suppliers, key=lambda x: -x.relevance):
        if left <= 0:
            break
        if sup.status != FOUND or sup.messages:
            continue
        if is_blocked(s, user.id, sup):
            sup.status = DECLINED
            continue
        channel = preferred_channel(user, sup)
        if channel is None:
            sup.status = NO_CONTACT
            continue
        if channel == "max" and campaign.autonomy >= 1 and not max_first_ok(s, user):
            continue  # в MAX — позже: пауза между диалогами, нерабочее время или дневной потолок
        info = (f"{brief}\n\nКому пишем: {sup.name}\nРубрики: {sup.categories}\n"
                f"О компании: {redact(sup.about)[:600]}")
        res = llm.json("first_message", system_prompt(prompts.first_message(campaign.mode), user, campaign.mode), info)
        body = str(res.get("body", "")).strip()
        if not body:
            continue
        msg = Message(supplier_id=sup.id, direction="out", channel=channel, kind="first",
                      subject=str(res.get("subject") or campaign.product)[:500],
                      body=body + "\n" + signature(user, campaign.mode), status="draft")
        sup.messages.append(msg)
        s.flush()
        left -= 1
        done += 1
        if campaign.autonomy >= 1 and channel in AUTO_CHANNELS:
            deliver(s, msg, mailer)
        else:
            add_event(s, user.id, "approval", f"{sup.name}: запрос готов, отправьте его", campaign.id, sup.id)
    s.commit()
    return done


def followups(s, campaign: Campaign, llm: LLM, mailer: Mailer = send_email) -> int:
    """Одно напоминание, если собеседник молчит. Только почтой, с уровня «Разведчик»
    и только при поиске поставщиков: покупателям без ответа повторно не пишем."""
    if campaign.contacts_only or campaign.autonomy < 1 or campaign.mode == "sell":
        return 0
    border = now() - timedelta(hours=settings.followup_after_hours)
    sent = 0
    for sup in campaign.suppliers:
        if sup.status != CONTACTED or sup.followups_sent >= 1 or sup.last_activity > border:
            continue
        if any(m.direction == "in" for m in sup.messages):
            continue
        last = sup.messages[-1] if sup.messages else None
        if not last or last.channel != "email" or last.status != "sent":
            continue
        res = llm.json("followup", system_prompt(prompts.followup(campaign.mode), campaign.user, campaign.mode),
                       prompts.campaign_brief(campaign, campaign.user) +
                       f"\n\nПервое сообщение:\n{redact(sup.messages[0].body)}")
        body = str(res.get("body", "")).strip()
        if not body:
            continue
        msg = Message(supplier_id=sup.id, direction="out", channel="email", kind="followup",
                      subject="Re: " + (sup.messages[0].subject or campaign.product),
                      body=body + "\n" + signature(campaign.user, campaign.mode), status="draft")
        sup.messages.append(msg)
        s.flush()
        if deliver(s, msg, mailer):
            sent += 1
    s.commit()
    return sent


# ---------------------------------------------------------------- ответы поставщиков

def transcript(sup: Supplier, limit: int = 12) -> str:
    lines = []
    for m in sup.messages[-limit:]:
        if m.status in ("cancelled", "failed"):
            continue
        who = "Мы" if m.direction == "out" else "Собеседник"
        if m.direction == "out" and m.status == "draft":
            who = "Мы (черновик, не отправлен)"
        lines.append(f"{who}: {redact(m.body)[:2000]}")
    return "\n\n".join(lines)


def _beyond_limit(campaign: Campaign, price: float) -> bool:
    if not campaign.limit_price:
        return False
    return price > campaign.limit_price if campaign.mode == "buy" else price < campaign.limit_price


def decide(campaign: Campaign, result: dict, incoming_text: str) -> tuple[bool, list[str], str]:
    """Решает по правилам уровня: (можно ли отправить ответ сам, причины позвать человека, новый статус)."""
    level = campaign.autonomy
    stage = str(result.get("stage") or "asked")
    reasons = human_reasons(incoming_text)
    if result.get("needs_human"):
        reasons.append(str(result.get("human_reason") or "ИИ просит решения человека"))

    status = {"asked": REPLIED, "quoted": REPLIED, "negotiating": NEGOTIATING,
              "agreed": AGREED, "declined": DECLINED}.get(stage, REPLIED)

    price = (result.get("offer") or {}).get("price")
    price = price if isinstance(price, (int, float)) else None

    if stage == "negotiating" and level < 2:
        reasons.append("поставщик предлагает торг — на вашем уровне ИИ не торгуется")
    if stage == "agreed":
        if level < 3:
            reasons.append("поставщик согласен — подтвердите договорённость")
            status = NEGOTIATING
        elif price is None:
            reasons.append("договорились, но цена не ясна")
            status = NEGOTIATING
        elif campaign.limit_price and _beyond_limit(campaign, price):
            word = "выше вашего максимума" if campaign.mode == "buy" else "ниже вашего минимума"
            reasons.append(f"цена {price:g} {word} {campaign.limit_price:g}")
            status = NEGOTIATING

    auto = level >= 1 and not reasons
    return auto, list(dict.fromkeys(r for r in reasons if r)), status


def handle_incoming(s, sup: Supplier, text: str, llm: LLM, *, channel: str = "email",
                    external_id: str = "", subject: str = "", mailer: Mailer = send_email) -> Message | None:
    """Сохраняет ответ поставщика и решает, что делать. Возвращает исходящий ответ (черновик или отправленный)."""
    campaign = sup.campaign
    user = campaign.user
    sup.messages.append(Message(direction="in", channel=channel, kind="incoming", subject=subject[:500],
                                body=text, status="received", external_id=external_id))
    sup.last_activity = now()
    # Ответ закрывает неотправленные черновики: ИИ напишет новый с учётом ответа.
    for m in sup.messages:
        if m.direction == "out" and m.status == "draft":
            m.status = "cancelled"
    s.flush()

    if is_opt_out(text) and len(text) < 400:
        _opt_out(s, sup)
        return None

    try:
        result = llm.json("reply", system_prompt(prompts.reply(campaign.mode), user, campaign.mode)
                          + "\n\nТвой уровень самостоятельности: " + prompts.AUTONOMY_LEVELS[campaign.autonomy]["rules"],
                          prompts.campaign_brief(campaign, user) + "\n\nПереписка:\n" + transcript(sup))
    except LLMError as exc:
        sup.needs_human = True
        sup.human_reason = f"ИИ недоступен: {exc}"
        sup.status = REPLIED if sup.status in (FOUND, CONTACTED) else sup.status
        add_event(s, user.id, "needs_human", f"{sup.name} ответил, но ИИ недоступен — посмотрите сами",
                  campaign.id, sup.id)
        s.commit()
        return None

    if result.get("opted_out") or result.get("stage") == "declined":
        _opt_out(s, sup, polite=bool(result.get("opted_out")))
        return None

    offer = result.get("offer") or {}
    merged = dict(sup.offer or {})
    for k, v in offer.items():
        if v not in (None, "", []):
            merged[k] = v
    sup.offer = merged
    sup.summary = str(result.get("summary") or sup.summary)[:2000]

    auto, reasons, status = decide(campaign, result, text)
    sup.status = status
    sup.needs_human = bool(reasons)
    sup.human_reason = "; ".join(reasons)

    reply_text = str(result.get("reply") or "").strip()
    out = None
    if reply_text:
        out = Message(direction="out", channel=channel, kind="reply",
                      subject=("Re: " + subject.removeprefix("Re: ")) if subject else "",
                      body=reply_text + "\n" + signature(user, campaign.mode), status="draft")
        sup.messages.append(out)
        s.flush()

    if offer.get("price") is not None or offer.get("price_text"):
        add_event(s, user.id, "offer", f"{sup.name}: {sup.summary or 'прислал предложение'}", campaign.id, sup.id)
    if status == AGREED:
        add_event(s, user.id, "agreed", f"{sup.name}: договорились. {sup.summary}", campaign.id, sup.id)
    if reasons:
        add_event(s, user.id, "needs_human", f"{sup.name}: нужен ваш ответ — {sup.human_reason}", campaign.id, sup.id)

    if out is not None and auto and channel in AUTO_CHANNELS:
        deliver(s, out, mailer)
    elif out is not None and not reasons:
        add_event(s, user.id, "approval", f"{sup.name}: ответ готов, отправьте его", campaign.id, sup.id)
    s.commit()
    return out


def _opt_out(s, sup: Supplier, polite: bool = True) -> None:
    user = sup.campaign.user
    sup.status = DECLINED
    sup.needs_human = False
    sup.human_reason = ""
    sup.summary = sup.summary or "Отказался"
    block(s, user.id, sup)
    for m in sup.messages:
        if m.direction == "out" and m.status == "draft":
            m.status = "cancelled"
    add_event(s, user.id, "declined", f"{sup.name}: отказался, больше не пишем", sup.campaign_id, sup.id)
    s.commit()


def process_mail(s, user: User, llm: LLM, fetch: Callable[[User, set[str], set[str]], list[Incoming]],
                 mailer: Mailer = send_email) -> int:
    """Забирает ответы поставщиков из почты и обрабатывает их."""
    sups = s.scalars(
        select(Supplier).join(Campaign)
        .where(Campaign.user_id == user.id, Campaign.contacts_only.is_(False), Supplier.email != "",
               Supplier.status.in_([CONTACTED, REPLIED, NEGOTIATING, AGREED]))
        .order_by(Supplier.last_activity.desc())
    ).all()
    by_email: dict[str, Supplier] = {}
    for sup in sups:
        by_email.setdefault(sup.email.lower(), sup)
    if not by_email:
        return 0
    known_ids = set(s.scalars(
        select(Message.external_id).join(Supplier).join(Campaign)
        .where(Campaign.user_id == user.id, Message.direction == "out", Message.external_id != "")
    ).all())
    count = 0
    for inc in fetch(user, set(by_email), known_ids):
        sup = None
        if inc.in_reply_to:
            msg = s.scalar(select(Message).where(Message.external_id == inc.in_reply_to))
            if msg and msg.supplier.campaign.user_id == user.id:
                sup = msg.supplier
        sup = sup or by_email.get(inc.sender)
        if not sup or (inc.message_id and s.scalar(select(Message).where(Message.external_id == inc.message_id))):
            continue
        handle_incoming(s, sup, inc.body, llm, channel="email", external_id=inc.message_id,
                        subject=inc.subject, mailer=mailer)
        count += 1
    return count


def process_max(s, user: User, llm: LLM, gateway=None, mailer: Mailer = send_email, limit: int = 50) -> int:
    """Забирает ответы из MAX (очередь шлюза) и обрабатывает их так же, как письма."""
    gw = gateway or gateway_for(user)
    count = 0
    for _ in range(limit):
        item = gw.receive()
        if item is None:
            break
        if isinstance(item, int):
            gw.delete(item)
            continue
        sup = s.scalar(
            select(Supplier).join(Campaign)
            .where(Campaign.user_id == user.id, Campaign.contacts_only.is_(False), Supplier.max_chat_id == item.chat_id)
            .order_by(Supplier.last_activity.desc())
        )
        duplicate = item.message_id and s.scalar(select(Message).where(Message.external_id == item.message_id))
        if sup and not duplicate and sup.status != DECLINED:
            handle_incoming(s, sup, item.text, llm, channel="max", external_id=item.message_id, mailer=mailer)
            count += 1
        gw.delete(item.receipt_id)  # чужие чаты пользователя не трогаем, только убираем из очереди шлюза
    return count
