import os

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["WORKER_ENABLED"] = "0"
os.environ["OSM_SEARCH"] = "false"  # тесты без сети
os.environ["ENV_FILE"] = "/nonexistent"
os.environ.pop("OPENAI_API_KEY", None)

import pytest  # noqa: E402

from app import llm as llm_mod  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.models import Campaign, User  # noqa: E402
from app.security import encrypt  # noqa: E402


class FakeLLM:
    """Отвечает заранее заданными JSON по назначению вызова."""

    def __init__(self):
        self.responses = {
            "search_queries": {"queries": ["производство упаковки"]},
            "first_message": {"subject": "Запрос цены", "body": "Здравствуйте! Я ИИ-помощник."},
            "followup": {"body": "Напоминаю о запросе."},
            "reply": {"stage": "quoted", "offer": {"price": 10}, "reply": "Спасибо!", "summary": "10 ₽"},
        }
        self.calls = []

    def json(self, purpose, system, user, *, fast=False):
        self.calls.append((purpose, system, user))
        r = self.responses[purpose]
        return r(system, user) if callable(r) else dict(r)


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture
def fake_llm():
    f = FakeLLM()
    llm_mod.set_llm(f)
    yield f
    llm_mod.set_llm(None)


@pytest.fixture
def session():
    with SessionLocal() as s:
        yield s


class Mailer:
    def __init__(self):
        self.sent = []

    def __call__(self, user, to, subject, body, in_reply_to=""):
        self.sent.append({"to": to, "subject": subject, "body": body, "in_reply_to": in_reply_to})
        return f"<m{len(self.sent)}@test>"


@pytest.fixture
def mailer():
    return Mailer()


def make_user(s, mail=True, **kw):
    u = User(email=kw.pop("email", "u@test.ru"), password_hash="x", company_name="Ромашка", **kw)
    if mail:
        u.smtp_host, u.imap_host, u.mail_login = "smtp.test", "imap.test", "buyer@test.ru"
        u.mail_password_enc = encrypt("pw")
    if "preferred_channel" not in kw:
        u.preferred_channel = "max"
    s.add(u)
    s.commit()
    return u


def make_campaign(s, user, **kw):
    kw.setdefault("product", "Крафт-пакеты")
    kw.setdefault("region", "Казань")
    c = Campaign(user_id=user.id, **kw)
    s.add(c)
    s.commit()
    return c
