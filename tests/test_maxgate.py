import json
from datetime import timedelta

import httpx
import pytest

from app import agent
from app.channels import ChannelError
from app.config import settings
from app.maxgate import IncomingMax, MaxGateway, parse_notification
from app.models import CONTACTED, DECLINED, Message, Supplier, now
from app.security import encrypt
from tests.conftest import make_campaign, make_user


# ---------------------------------------------------------------- HTTP-клиент шлюза

def gateway_with(handler):
    return MaxGateway("1100000001", "tok", client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_gateway_urls_and_bodies():
    seen = []

    def handler(req: httpx.Request):
        seen.append((req.method, req.url.path, json.loads(req.content or b"null")))
        if req.url.path.endswith("/checkAccount/tok"):
            return httpx.Response(200, json={"existsMax": True, "chatId": "10000042"})
        if req.url.path.endswith("/sendMessage/tok"):
            return httpx.Response(200, json={"idMessage": "M1"})
        if req.url.path.endswith("/getStateInstance/tok"):
            return httpx.Response(200, json={"stateInstance": "authorized"})
        return httpx.Response(404)

    gw = gateway_with(handler)
    assert gw.state() == "authorized"
    assert gw.check_account("79001112233") == "10000042"
    assert gw.send("10000042", "Привет") == "M1"
    assert seen[1] == ("POST", "/v3/waInstance1100000001/checkAccount/tok", {"phoneNumber": 79001112233})
    assert seen[2] == ("POST", "/v3/waInstance1100000001/sendMessage/tok", {"chatId": "10000042", "message": "Привет"})


def test_gateway_no_account_and_errors():
    gw = gateway_with(lambda r: httpx.Response(200, json={"existsMax": False}))
    assert gw.check_account("79001112233") is None
    with pytest.raises(ChannelError, match="токен"):
        gateway_with(lambda r: httpx.Response(401)).state()


def test_gateway_receive_queue():
    queue = [
        {"receiptId": 1, "body": {"typeWebhook": "outgoingMessageStatus"}},
        {"receiptId": 2, "body": {"typeWebhook": "incomingMessageReceived", "idMessage": "IN1",
                                  "senderData": {"chatId": "10000042"},
                                  "messageData": {"typeMessage": "textMessage",
                                                  "textMessageData": {"textMessage": "Цена 10 ₽"}}}},
    ]
    deleted = []

    def handler(req):
        if "receiveNotification" in req.url.path:
            return httpx.Response(200, json=queue.pop(0)) if queue else httpx.Response(200, text="null")
        if "deleteNotification" in req.url.path:
            deleted.append(req.url.path.rsplit("/", 1)[-1])
            return httpx.Response(200, json={"result": True})
        return httpx.Response(404)

    gw = gateway_with(handler)
    assert gw.receive() == 1
    item = gw.receive()
    assert isinstance(item, IncomingMax) and item.chat_id == "10000042" and item.text == "Цена 10 ₽"
    assert gw.receive() is None
    gw.delete(2)
    assert deleted == ["2"]


def test_parse_extended_text():
    body = {"typeWebhook": "incomingMessageReceived", "senderData": {"chatId": "5"},
            "messageData": {"extendedTextMessageData": {"text": "ок"}}}
    assert parse_notification(body) == ("5", "ок", "")


# ---------------------------------------------------------------- агент с MAX

class FakeGateway:
    def __init__(self, accounts=None):
        self.accounts = accounts if accounts is not None else {"79001112233": "C1"}
        self.sent = []
        self.queue = []
        self.deleted = []

    def check_account(self, phone):
        return self.accounts.get(phone)

    def send(self, chat_id, text):
        self.sent.append((chat_id, text))
        return f"G{len(self.sent)}"

    def receive(self):
        return self.queue.pop(0) if self.queue else None

    def delete(self, receipt):
        self.deleted.append(receipt)


@pytest.fixture
def gw(monkeypatch):
    g = FakeGateway()
    monkeypatch.setattr(agent, "gateway_for", lambda user: g)
    monkeypatch.setattr(settings, "work_hours", "0-24")
    return g


def max_user(session, **kw):
    return make_user(session, mail=False, max_gw_instance="1100000001", max_gw_token_enc=encrypt("tok"), **kw)


def add(session, c, name="ПакПром", phone="+7 900 111 22 33", **kw):
    sup = Supplier(campaign_id=c.id, name=name, phone=phone, relevance=90, **kw)
    session.add(sup)
    session.commit()
    return sup


def test_writes_first_in_max(session, fake_llm, gw):
    u = max_user(session)
    c = make_campaign(session, u, autonomy=1)
    sup = add(session, c)
    agent.outreach(session, c, fake_llm)
    assert gw.sent and gw.sent[0][0] == "C1" and "ответьте «нет»" in gw.sent[0][1]
    assert sup.status == CONTACTED and sup.max_chat_id == "C1" and sup.messages[0].channel == "max"


def test_level0_max_is_draft_until_approved(session, fake_llm, gw):
    u = max_user(session)
    c = make_campaign(session, u, autonomy=0)
    sup = add(session, c)
    agent.outreach(session, c, fake_llm)
    assert gw.sent == [] and sup.messages[0].status == "draft" and sup.messages[0].channel == "max"
    assert agent.deliver(session, sup.messages[0]) and gw.sent


def test_pause_between_new_dialogs_and_daily_cap(session, fake_llm, gw, monkeypatch):
    monkeypatch.setattr(settings, "max_min_gap_sec", 600)
    u = max_user(session)
    c = make_campaign(session, u, autonomy=1)
    gw.accounts = {f"7900111223{i}": f"C{i}" for i in range(5)}
    for i in range(5):
        add(session, c, name=f"S{i}", phone=f"+7900111223{i}")
    agent.outreach(session, c, fake_llm)
    assert len(gw.sent) == 1  # дальше — после паузы
    agent.outreach(session, c, fake_llm)
    assert len(gw.sent) == 1
    session.query(Message).update({Message.sent_at: now() - timedelta(minutes=11)})
    session.commit()
    agent.outreach(session, c, fake_llm)
    assert len(gw.sent) == 2

    monkeypatch.setattr(settings, "max_min_gap_sec", 0)
    monkeypatch.setattr(settings, "max_daily_limit", 3)
    agent.outreach(session, c, fake_llm)
    assert len(gw.sent) == 3


def test_outside_work_hours_waits(session, fake_llm, gw, monkeypatch):
    monkeypatch.setattr(settings, "work_hours", "0-0")
    u = max_user(session)
    c = make_campaign(session, u, autonomy=1)
    sup = add(session, c)
    agent.outreach(session, c, fake_llm)
    assert gw.sent == [] and sup.messages == []


def test_no_max_on_number_falls_back(session, fake_llm, gw):
    gw.accounts = {}
    u = max_user(session)
    c = make_campaign(session, u, autonomy=1)
    sup = add(session, c)
    agent.outreach(session, c, fake_llm)
    assert gw.sent == [] and sup.no_max and sup.messages[0].channel == "manual"
    assert sup.messages[0].status == "draft"


def test_replies_from_max_are_handled_and_answered(session, fake_llm, gw):
    u = max_user(session)
    c = make_campaign(session, u, autonomy=1)
    sup = add(session, c)
    agent.outreach(session, c, fake_llm)
    gw.queue = [7, IncomingMax(receipt_id=8, chat_id="C1", text="Цена 10, партия от 1000", message_id="IN1"),
                IncomingMax(receipt_id=9, chat_id="OTHER", text="Привет, как дела?", message_id="IN2")]
    assert agent.process_max(session, u, fake_llm) == 1
    assert gw.deleted == [7, 8, 9]
    assert sup.offer["price"] == 10 and len(gw.sent) == 2  # ответ ушёл в MAX автоматически
    # повтор того же сообщения не обрабатывается дважды
    gw.queue = [IncomingMax(receipt_id=10, chat_id="C1", text="Цена 10, партия от 1000", message_id="IN1")]
    assert agent.process_max(session, u, fake_llm) == 0


def test_opt_out_in_max_stops_everything(session, fake_llm, gw):
    u = max_user(session)
    c = make_campaign(session, u, autonomy=1)
    sup = add(session, c)
    agent.outreach(session, c, fake_llm)
    gw.queue = [IncomingMax(receipt_id=1, chat_id="C1", text="Не пишите мне больше", message_id="X")]
    agent.process_max(session, u, fake_llm)
    assert sup.status == DECLINED and len(gw.sent) == 1
