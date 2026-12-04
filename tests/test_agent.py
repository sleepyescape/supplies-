from datetime import timedelta

from sqlalchemy import select

from app import agent
from app.config import settings
from app.models import (
    AGREED, CONTACTED, DECLINED, FOUND, NEGOTIATING, NO_CONTACT, REJECTED, REPLIED,
    Blocklist, Event, Message, Supplier, now,
)
from app.search import Candidate, SearchProvider
from tests.conftest import make_campaign, make_user


class FakeProvider(SearchProvider):
    name = "fake"

    def __init__(self, items):
        self.items = items

    def search(self, query, region, limit=20):
        return list(self.items)


def add_sup(s, c, **kw):
    kw.setdefault("name", "ПакПром")
    kw.setdefault("email", "sales@pak.ru")
    kw.setdefault("relevance", 90)
    sup = Supplier(campaign_id=c.id, **kw)
    s.add(sup)
    s.commit()
    return sup


def test_search_dedups_scores_and_rejects(session, fake_llm):
    u = make_user(session)
    c = make_campaign(session, u, status="searching")
    items = [
        Candidate(name="ПакПром", website="https://www.pak.ru/", phone="+7 843 1", source="fake"),
        Candidate(name="ПакПром филиал", website="http://pak.ru/about", source="fake"),  # дубль по сайту
        Candidate(name="Кафе", phone="+7 900 000 00 00", source="fake"),
        Candidate(name="Без контактов", source="fake"),
    ]
    fake_llm.responses["score"] = {"items": [
        {"id": 0, "score": 90, "reason": "производитель"},
        {"id": 1, "score": 10, "reason": "кафе"},
        {"id": 2, "score": 80, "reason": "?"},
    ]}
    good = agent.run_search(session, c, fake_llm, [FakeProvider(items)])
    sups = {x.name: x for x in c.suppliers}
    assert len(sups) == 3 and good == 1
    assert sups["ПакПром"].status == FOUND
    assert sups["Кафе"].status == REJECTED
    assert sups["Без контактов"].status == NO_CONTACT
    assert c.status == "active"


def test_search_without_providers_explains(session, fake_llm):
    u = make_user(session)
    c = make_campaign(session, u, status="searching")
    assert agent.run_search(session, c, fake_llm, []) == 0
    assert "YANDEX_MAPS_API_KEY" in c.search_note and c.status == "active"


def test_level0_only_drafts(session, fake_llm, mailer):
    u = make_user(session)
    c = make_campaign(session, u, autonomy=0)
    sup = add_sup(session, c)
    agent.outreach(session, c, fake_llm, mailer)
    assert mailer.sent == []
    assert sup.messages[0].status == "draft" and sup.status == FOUND
    assert "ИИ-помощник по закупкам Ромашка" in sup.messages[0].body
    assert "ответьте «нет»" in sup.messages[0].body


def test_level1_sends_email_and_respects_daily_limit(session, fake_llm, mailer):
    u = make_user(session, daily_limit=2)
    c = make_campaign(session, u, autonomy=1)
    for i in range(4):
        add_sup(session, c, name=f"S{i}", email=f"s{i}@x.ru")
    agent.outreach(session, c, fake_llm, mailer)
    assert len(mailer.sent) == 2
    assert sum(1 for x in c.suppliers if x.status == CONTACTED) == 2
    agent.outreach(session, c, fake_llm, mailer)
    assert len(mailer.sent) == 2  # лимит на сегодня исчерпан


def test_mobile_without_gateway_is_manual_draft(session, fake_llm, mailer):
    u = make_user(session, mail=True)  # почта есть, но главный канал — MAX, а шлюз не подключён
    c = make_campaign(session, u, autonomy=3)
    sup = add_sup(session, c, phone="+7 900 111 22 33")
    agent.outreach(session, c, fake_llm, mailer)
    assert mailer.sent == [] and sup.messages[0].channel == "manual" and sup.messages[0].status == "draft"


def test_landline_falls_back_to_email_then_manual(session, fake_llm, mailer):
    u = make_user(session, mail=True)
    c = make_campaign(session, u, autonomy=1)
    by_mail = add_sup(session, c, name="A", phone="+7 (843) 200-00-00")
    no_mail = add_sup(session, c, name="B", email="", phone="+7 (843) 200-00-01")
    agent.outreach(session, c, fake_llm, mailer)
    assert by_mail.messages[0].channel == "email" and by_mail.status == CONTACTED
    assert no_mail.messages[0].channel == "manual" and no_mail.messages[0].status == "draft"


def test_email_preferred(session, fake_llm, mailer):
    u = make_user(session, mail=True, preferred_channel="email")
    c = make_campaign(session, u, autonomy=1)
    sup = add_sup(session, c, phone="+7 900 111 22 33")
    agent.outreach(session, c, fake_llm, mailer)
    assert sup.messages[0].channel == "email" and len(mailer.sent) == 1


def test_mobile_number_detection():
    assert agent.mobile_number(Supplier(phone="8 (900) 111-22-33")) == "+79001112233"
    assert agent.mobile_number(Supplier(phone="+7 843 200 00 00")) == ""
    assert agent.mobile_number(Supplier(phone="", whatsapp="https://wa.me/79005556677")) == "+79005556677"


def test_persona_employee_in_prompt_and_signature(session, fake_llm, mailer):
    u = make_user(session, preferred_channel="email", persona_style="employee", persona_name="Анна",
                  persona_position="менеджер по закупкам", contact_phone="+7 900 000 00 00")
    c = make_campaign(session, u, autonomy=1)
    add_sup(session, c)
    agent.outreach(session, c, fake_llm, mailer)
    system = [x for x in fake_llm.calls if x[0] == "first_message"][0][1]
    assert "Анна, менеджер по закупкам компании Ромашка" in system
    assert "ответь честно" in system  # на прямой вопрос «вы бот?»
    body = mailer.sent[0]["body"]
    assert "Анна, менеджер по закупкам\nРомашка" in body and "ИИ" not in body.split("—")[-1].split("Если")[0]
    assert "ответьте «нет»" in body


def test_persona_custom_signature(session):
    from app import persona
    u = make_user(session, persona_style="custom", persona_intro="Я Пётр из «Ромашки».",
                  persona_signature="Пётр\nРомашка")
    assert persona.intro(u, "buy") == "Я Пётр из «Ромашки»."
    sig = persona.signature(u, "sell")
    assert sig.startswith("\n—\nПётр\nРомашка") and "ответьте «нет»" in sig
    assert persona.preview(u, "buy")["greeting"] == "Здравствуйте! Я Пётр из «Ромашки»."


def test_sell_mode_has_lower_limit_and_no_followups(session, fake_llm, mailer, monkeypatch):
    monkeypatch.setattr(settings, "sell_daily_limit", 3)
    u = make_user(session, daily_limit=50)
    c = make_campaign(session, u, autonomy=1, mode="sell", audience="кофейни")
    for i in range(6):
        add_sup(session, c, name=f"S{i}", email=f"s{i}@x.ru")
    agent.outreach(session, c, fake_llm, mailer)
    assert len(mailer.sent) == 3
    assert "ИИ-помощник отдела продаж" in mailer.sent[0]["body"]
    first_call = [x for x in fake_llm.calls if x[0] == "first_message"][0]
    assert "покупател" in first_call[1] and "кофейни" in first_call[2]
    for sup in c.suppliers:
        sup.last_activity = now() - timedelta(days=10)
    session.commit()
    assert agent.followups(session, c, fake_llm, mailer) == 0


def test_followup_once_in_buy_mode(session, fake_llm, mailer):
    u = make_user(session)
    c = make_campaign(session, u, autonomy=1)
    sup = add_sup(session, c)
    agent.outreach(session, c, fake_llm, mailer)
    sup.last_activity = now() - timedelta(days=4)
    session.commit()
    assert agent.followups(session, c, fake_llm, mailer) == 1
    assert mailer.sent[-1]["in_reply_to"] == "<m1@test>"
    sup.last_activity = now() - timedelta(days=4)
    session.commit()
    assert agent.followups(session, c, fake_llm, mailer) == 0


def test_opt_out_blocks_forever(session, fake_llm, mailer):
    u = make_user(session)
    c = make_campaign(session, u, autonomy=1)
    sup = add_sup(session, c)
    agent.outreach(session, c, fake_llm, mailer)
    agent.handle_incoming(session, sup, "Не пишите нам больше", fake_llm, mailer=mailer)
    assert sup.status == DECLINED
    assert session.scalar(select(Blocklist).where(Blocklist.contact == "sales@pak.ru"))
    assert not any(x[0] == "reply" for x in fake_llm.calls)  # в ИИ даже не отправляли

    c2 = make_campaign(session, u, autonomy=1, product="Другое")
    again = add_sup(session, c2, name="ПакПром снова")
    sent_before = len(mailer.sent)
    agent.outreach(session, c2, fake_llm, mailer)
    assert len(mailer.sent) == sent_before and again.status == DECLINED


def test_quote_is_answered_automatically_on_level1(session, fake_llm, mailer):
    u = make_user(session)
    c = make_campaign(session, u, autonomy=1)
    sup = add_sup(session, c)
    agent.outreach(session, c, fake_llm, mailer)
    out = agent.handle_incoming(session, sup, "Цена 10 руб/шт, партия от 1000", fake_llm, mailer=mailer)
    assert sup.status == REPLIED and sup.offer["price"] == 10 and not sup.needs_human
    assert out.status == "sent" and mailer.sent[-1]["in_reply_to"] == "<m1@test>"
    # переписка в ИИ уходит без контактов
    reply_call = [x for x in fake_llm.calls if x[0] == "reply"][0]
    assert "sales@pak.ru" not in reply_call[2]


def test_level1_does_not_negotiate(session, fake_llm, mailer):
    u = make_user(session)
    c = make_campaign(session, u, autonomy=1)
    sup = add_sup(session, c)
    fake_llm.responses["reply"] = {"stage": "negotiating", "offer": {"price": 12}, "reply": "Может 9?"}
    out = agent.handle_incoming(session, sup, "Могу 12, если берёте больше", fake_llm, mailer=mailer)
    assert sup.needs_human and out.status == "draft" and mailer.sent == []


def test_agreement_needs_human_below_level3(session, fake_llm, mailer):
    u = make_user(session)
    c = make_campaign(session, u, autonomy=2, limit_price=15)
    sup = add_sup(session, c)
    fake_llm.responses["reply"] = {"stage": "agreed", "offer": {"price": 11}, "reply": "Отлично!"}
    out = agent.handle_incoming(session, sup, "Согласны на 11", fake_llm, mailer=mailer)
    assert sup.status == NEGOTIATING and sup.needs_human and out.status == "draft" and mailer.sent == []


def test_level3_agrees_within_limit(session, fake_llm, mailer):
    u = make_user(session)
    c = make_campaign(session, u, autonomy=3, limit_price=15)
    sup = add_sup(session, c)
    fake_llm.responses["reply"] = {"stage": "agreed", "offer": {"price": 11}, "reply": "Договорились."}
    out = agent.handle_incoming(session, sup, "Хорошо, 11 рублей", fake_llm, mailer=mailer)
    assert sup.status == AGREED and not sup.needs_human and out.status == "sent"
    kinds = {e.kind for e in session.scalars(select(Event)).all()}
    assert "agreed" in kinds


def test_level3_price_over_limit_needs_human(session, fake_llm, mailer):
    u = make_user(session)
    c = make_campaign(session, u, autonomy=3, limit_price=15)
    sup = add_sup(session, c)
    fake_llm.responses["reply"] = {"stage": "agreed", "offer": {"price": 20}, "reply": "Ок"}
    agent.handle_incoming(session, sup, "Только 20", fake_llm, mailer=mailer)
    assert sup.needs_human and "выше вашего максимума" in sup.human_reason and mailer.sent == []


def test_sell_mode_price_below_minimum_needs_human(session, fake_llm, mailer):
    u = make_user(session)
    c = make_campaign(session, u, autonomy=3, mode="sell", limit_price=100)
    sup = add_sup(session, c)
    fake_llm.responses["reply"] = {"stage": "agreed", "offer": {"price": 80}, "reply": "Ок"}
    agent.handle_incoming(session, sup, "Возьмём по 80", fake_llm, mailer=mailer)
    assert sup.needs_human and "ниже вашего минимума" in sup.human_reason


def test_contract_and_prepayment_go_to_human_even_on_level3(session, fake_llm, mailer):
    u = make_user(session)
    c = make_campaign(session, u, autonomy=3)
    sup = add_sup(session, c)
    agent.handle_incoming(session, sup, "Цена 10, работаем по предоплате, пришлём договор", fake_llm, mailer=mailer)
    assert sup.needs_human and "договор" in sup.human_reason and mailer.sent == []


def test_process_mail_matches_by_thread_and_skips_duplicates(session, fake_llm, mailer):
    from app.channels import Incoming

    u = make_user(session)
    c = make_campaign(session, u, autonomy=1)
    sup = add_sup(session, c)
    agent.outreach(session, c, fake_llm, mailer)
    inc = Incoming(sender="other@pak.ru", subject="Re: Запрос цены", body="Цена 10",
                   message_id="<r1@pak>", in_reply_to="<m1@test>")
    assert agent.process_mail(session, u, fake_llm, lambda user, known, ids: [inc], mailer) == 1
    assert any(m.direction == "in" for m in sup.messages)
    assert agent.process_mail(session, u, fake_llm, lambda user, known, ids: [inc], mailer) == 0


def test_deliver_refuses_blocked(session, fake_llm, mailer):
    u = make_user(session)
    c = make_campaign(session, u, autonomy=0)
    sup = add_sup(session, c)
    agent.outreach(session, c, fake_llm, mailer)
    session.add(Blocklist(user_id=u.id, contact="sales@pak.ru"))
    session.commit()
    msg = session.scalar(select(Message))
    assert agent.deliver(session, msg, mailer) is False and msg.status == "cancelled" and mailer.sent == []
