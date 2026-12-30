"""Directory searches work without a model and never turn into outreach later."""
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select

from app import agent, worker
from app.config import settings
from app.db import init_db, SessionLocal
from app.main import app
from app.models import Campaign, Event, Message, Supplier
from app.search import Candidate, configured_providers, osm, overpass
from tests.conftest import make_campaign, make_user


def test_update_from_v1(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/legacy.db")
    init_db(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE campaigns DROP COLUMN contacts_only")
        conn.exec_driver_sql("INSERT INTO campaigns (id,user_id,mode,product,region,audience,details,quantity,price_unit,autonomy,status,search_queries,search_note,created_at) VALUES (9,1,'buy','Кофе','Казань','','','','руб',1,'paused','[]','',CURRENT_TIMESTAMP)")
    init_db(engine)
    init_db(engine)
    assert 'contacts_only' in {x["name"] for x in inspect(engine).get_columns("campaigns")}
    with engine.connect() as conn:
        assert conn.execute(select(Campaign.product, Campaign.contacts_only, Campaign.status)).one() == ("Кофе", False, "paused")
    engine.dispose()


def test_only_allowed_sources(monkeypatch):
    for k in ("osm_search", "yandex_maps_api_key", "twogis_api_key", "dadata_api_key"):
        monkeypatch.setattr(settings, k, True if k == "osm_search" else "dummy")
    assert [p.name for p in configured_providers(contacts_only=True)] == ["osm", "overpass", "dadata"]
    monkeypatch.setattr(settings, "dadata_api_key", "")
    assert [p.name for p in configured_providers(contacts_only=True)] == ["osm", "overpass"]


def test_category_queries():
    calls = []
    def reply(req):
        calls.append(req.url.params)
        if req.url.params.get("q") == "Казань":
            return httpx.Response(200, json=[{"category":"place", "boundingbox":["55","56","48","49"]}])
        return httpx.Response(200, json=[] if "q" in req.url.params else {"elements": []})

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        osm.OsmProvider(client=client, min_interval=0).search("Кофейни", "Казань")
        overpass.OverpassProvider(client=client).search("КОФЕЙНЯ", "Казань")
    assert calls[1]["q"] == "[cafe]" and calls[1]["bounded"] == "1"
    assert calls[1]["viewbox"] == "48,56,49,55"
    assert '["amenity"="cafe"]' in calls[2]["data"]
    assert osm.category("Кофейня у дома") is None


class Directory:
    name = "osm"
    def __init__(self):
        self.queries = []

    def search(self, query, region, limit):
        self.queries.append((query, region))
        return [Candidate(name="Кофейня", website="example.org", source="osm"),
                Candidate(name="Кофейня", website="https://example.org", phone="+79000000000"),
                Candidate(name="Только адрес", address="Казань", source="dadata")]


@pytest.mark.parametrize("configured", [True, False])
def test_contact_search_without_model_calls(monkeypatch, configured):
    directory = Directory()
    def providers(*, contacts_only):
        assert contacts_only
        return [directory]

    def enrich(c):
        if c.website:
            c.email = "contact@example.org"
        return c

    monkeypatch.setattr(settings, "openai_api_key", "unused-dummy-key" if configured else "")
    monkeypatch.setattr(settings, "worker_enabled", True)
    monkeypatch.setattr(worker, "run_forever", _idle)
    monkeypatch.setattr(worker, "configured_providers", providers)
    monkeypatch.setattr(worker, "enrich", enrich)
    monkeypatch.setattr(app.state, "desktop", True, raising=False)
    monkeypatch.setattr(worker, "get_llm", lambda: pytest.fail("unexpected model initialization"))
    monkeypatch.setattr(agent, "outreach", lambda *a: pytest.fail("unexpected outreach"))
    with TestClient(app) as cl:
        assert cl.post("/api/register", json={"email":"user@test.ru", "password":"testing-only-123",
                                              "consent":True}).status_code == 200
        data = {"mode":"sell", "product":"Стаканы", "audience":"Кофейни", "region":"Казань", "autonomy":3}
        if configured:
            data["contacts_only"] = True
        first = cl.post("/api/campaigns", json=data).json()
        assert first["contacts_only"] and not first["autonomy"]
        path = f"/api/campaigns/{first['id']}"
        result = cl.get(path).json()
        assert result["status"] == "done" and result["search_queries"] == ["Кофейни"]
        assert directory.queries == [("Кофейни", "Казань")]
        assert len(result["suppliers"]) == 2
        sup = next(x for x in result["suppliers"] if x["phone"])
        assert sup["email"] == "contact@example.org" and sup["status"] == "found"
        assert result["counts"]["no_contact"] == 1
        monkeypatch.setattr(settings, "openai_api_key", "unused-dummy-key")
        assert cl.patch(path, json={"autonomy":2}).status_code == 400
        assert cl.patch(path, json={"status":"active"}).status_code == 400
        for action in ("send","incoming"):
            assert cl.post(f"/api/suppliers/{sup['id']}/{action}", json={"text":"Запрос"}).status_code == 400
        assert cl.patch(path, json={"status":"searching"}).is_success
        assert len(cl.get(path).json()["suppliers"]) == 2
        with SessionLocal() as s:
            assert s.scalar(select(Message)) is None
            assert s.scalar(select(Event)).notified


async def _idle():
    pass


def test_worker_without_key_preserves_errors_and_stoplist(session, monkeypatch):
    user = make_user(session, mail=False)
    old = make_campaign(session, user)
    c = make_campaign(session, user, contacts_only=True)
    agent.block(session, user.id, Supplier(phone="+79000000000"))
    session.commit()
    class Bad:
        name = "dadata"
        def search(self, *args, **kwargs):
            raise ValueError("private-response")

    monkeypatch.setattr(worker, "configured_providers", lambda **kw: [Bad(), Directory()])
    monkeypatch.setattr(worker, "enrich", lambda c:c)
    monkeypatch.setattr(worker, "get_llm", lambda: pytest.fail("no key"))
    worker.tick()
    session.refresh(c)
    assert c.status == "done" and "DaData" in c.search_note and "private-response" not in c.search_note
    assert {s.status for s in c.suppliers} == {"declined", "no_contact"}
    session.refresh(old)
    assert old.status == "searching"


def test_no_outreach_after_key_added(session, monkeypatch, fake_llm, mailer):
    user = make_user(session, mail=False)
    c = make_campaign(session, user, contacts_only=True, status="active", autonomy=3)
    c.suppliers.append(Supplier(name="Кофейня", phone="+79000000000"))
    session.commit()
    worker.tick()
    assert agent.outreach(session, c, fake_llm, mailer) == 0
    assert agent.followups(session, c, fake_llm, mailer) == 0
    assert not mailer.sent and not fake_llm.calls


def test_unknown_region_does_not_run_an_unbounded_category_lookup():
    calls = []
    def reply(req):
        calls.append(req.url.params["q"])
        return httpx.Response(200, json=[])

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        with pytest.raises(ValueError, match="Регион"):
            osm.OsmProvider(client=client, min_interval=0).search("кафе", "нет такого города")
    assert calls == ["нет такого города"]


@pytest.mark.parametrize("code,meaning", [(401, "Ключ"), (402, "бюджет"), (403, "доступ"),
                                           (429, "лимит"), (503, "позже")])
def test_proxy_error_is_actionable_without_exposing_provider_response(code, meaning, monkeypatch, session):
    import json
    from app import llm
    from openai import OpenAI
    monkeypatch.setattr(settings, "openai_base_url", "https://api.proxyapi.ru/v1")
    monkeypatch.setattr(settings, "llm_model_fast", "openai/gpt-5.4-nano")
    monkeypatch.setattr(settings, "llm_reasoning_effort", "")
    requests = []
    def fail(request):
        requests.append(json.loads(request.content))
        return httpx.Response(code, json={"error":{"message":"private-response"}})

    with httpx.Client(transport=httpx.MockTransport(fail)) as client:
        obj = llm.OpenAILLM.__new__(llm.OpenAILLM)
        obj.client = OpenAI(api_key="unused-placeholder", base_url=settings.openai_base_url,
                            http_client=client, max_retries=0)
        monkeypatch.setattr(llm, "_llm", obj)
        c = make_campaign(session, make_user(session, mail=False))
        monkeypatch.setattr(worker, "configured_providers", lambda: [Directory()])
        worker.tick()
        session.refresh(c)
        assert c.status == "paused"
        assert str(code) in c.search_note and meaning in c.search_note
        assert "private-response" not in c.search_note
        assert "unused-placeholder" not in c.search_note
        assert requests[0]["max_completion_tokens"] == 2048
        assert requests[0]["model"] == "openai/gpt-5.4-nano"


def test_reasoning_effort_for_gateway_models():
    from app.llm import reasoning_effort
    assert reasoning_effort("openai/gpt-5.4-mini", "minimal") == "low"
    assert reasoning_effort("gpt-5-mini", "minimal") == "minimal"
    assert reasoning_effort("openai/gpt-4.1-mini", "minimal") == ""  # не рассуждающая модель
    assert reasoning_effort("o4-mini", "low") == "low"
    assert reasoning_effort("gpt-5-mini", "") == ""


def test_rejected_effort_is_retried_without_it(monkeypatch, session):
    import json
    from app import llm
    from openai import OpenAI
    monkeypatch.setattr(settings, "openai_base_url", "https://api.proxyapi.ru/v1")
    monkeypatch.setattr(settings, "llm_model_fast", "openai/gpt-5.4-nano")
    monkeypatch.setattr(settings, "llm_reasoning_effort", "minimal")
    requests = []

    def answer(request):
        body = json.loads(request.content)
        requests.append(body)
        if "reasoning_effort" in body:
            return httpx.Response(400, json={"error": {"message": "unsupported value"}})
        return httpx.Response(200, json={"id": "x", "object": "chat.completion", "created": 0, "model": body["model"],
                                         "choices": [{"index": 0, "finish_reason": "stop",
                                                      "message": {"role": "assistant", "content": '{"queries": ["кофейни"]}'}}]})

    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        obj = llm.OpenAILLM.__new__(llm.OpenAILLM)
        obj.client = OpenAI(api_key="unused-placeholder", base_url=settings.openai_base_url,
                            http_client=client, max_retries=0)
        assert obj.json("search_queries", "s", "u", fast=True) == {"queries": ["кофейни"]}
    assert requests[0]["reasoning_effort"] == "low" and "reasoning_effort" not in requests[1]


def test_connection_error_names_its_cause_without_details():
    import ssl
    from openai import APIConnectionError
    from app.llm import provider_error
    req = httpx.Request("POST", "https://api.proxyapi.ru/v1/chat")
    try:
        try:
            raise ssl.SSLCertVerificationError("secret-detail")
        except ssl.SSLError as inner:
            raise APIConnectionError(request=req) from httpx.ConnectError("x", request=req)
    except APIConnectionError as exc:
        exc.__cause__.__cause__ = ssl.SSLCertVerificationError("secret-detail")
        msg = str(provider_error(exc, "m"))
    assert "сертификат" in msg and "SSLCertVerificationError" in msg and "secret-detail" not in msg
    plain = str(provider_error(APIConnectionError(request=req), "m"))
    assert "Нет соединения" in plain and "APIConnectionError" in plain
