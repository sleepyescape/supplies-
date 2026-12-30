"""Desktop tests. Everything runs in memory, without external services or devices."""
import asyncio
import time
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from starlette.requests import Request
from starlette.responses import Response

from app import agent, desktop, llm
from app.config import settings
from app.main import CampaignIn
from app.models import DesktopKeys
from app.search import Candidate
from app.search.website import enrich
from tests.conftest import make_user, make_campaign


def test_invitation_expires_and_cannot_be_replayed(tmp_path):
    t = desktop.Tunnel(Path("unused"), 18238, tmp_path / "host")
    t.permanent("office.example.org")
    code = t.issue().split("/")[-1]
    code2 = t.issue().split("/")[-1]
    assert not t.redeem(code)
    assert t.redeem(code2) == t.device
    assert not t.redeem(code2)
    old = t.device
    code = t.issue().split("/")[-1]
    with patch.object(time, "monotonic", return_value=t.deadline + 1):
        assert not t.redeem(code)
    t.stop(closing=True)
    t.resume()
    assert t.device == old and t.url == "https://office.example.org"
    t.stop()
    assert t.device != old and not t.url and not t.config.exists()


@pytest.mark.parametrize("domain", ["https://a.b/x", "127.0.0.1", "localhost", "one.trycloudflare.com", "me@host.ru"])
def test_reject_bad_domain(domain):
    with pytest.raises(ValueError):
        desktop.Tunnel(Path("unused"), 1).permanent(domain)


def test_laptop_control_and_membership():
    t = desktop.Tunnel(Path("unused"), 18238)
    t.permanent("app.example.org")
    gate = desktop.Gate(18237, t)

    async def api(_):
        return Response("ok", headers={"Set-Cookie": "session=example; HttpOnly"})

    def call(path, host="app.example.org", port=18238, origin="", paired=True, proto="https"):
        h = {"host": host, "x-forwarded-proto": proto, "origin": origin, "x-snab": "1"}
        if paired:
            h["cookie"] = "__Host-snab-device=" + t.device
        req = Request({"type": "http", "path": path, "method": "POST" if origin else "GET",
                       "server": ("127.0.0.1", port), "headers": httpx.Headers(h).raw})
        return asyncio.run(gate.dispatch(req, api))

    assert call("/api/host", "127.0.0.1:18237", 18237).status_code == 200
    assert call("/api/host").status_code == 403
    assert call("/api/host", "127.0.0.1:18237").status_code == 403
    assert call("/api/meta", paired=False).status_code == 428
    assert call("/api/keys", origin="https://elsewhere.example.org").status_code == 403
    assert call("/api/pair", origin=t.url, paired=False).status_code == 200
    assert call("/api/meta", proto="http").status_code == 403
    response = call("/api/keys", origin=t.url)
    assert "Secure" in response.headers["Set-Cookie"]
    assert response.headers["Cache-Control"] == "no-store"
    t.stop()
    assert call("/api/meta").status_code == 403


def test_encrypted_setup_keep_clear(session, monkeypatch):
    for k in ("openai_api_key","dadata_api_key","llm_monthly_budget_rub"):
        monkeypatch.setattr(settings, k, getattr(settings, k))
    monkeypatch.setattr(llm, "_llm", None)
    u = make_user(session)
    payload = desktop.KeysIn(proxy="placeholder-1", dadata="placeholder-2", budget=150)
    assert desktop.store_keys(payload, u, session) == {"proxy": True, "dadata": True, "budget": 150}
    row = session.get(DesktopKeys, u.id)
    assert "placeholder" not in row.proxy + row.dadata
    desktop.apply_keys(None)
    desktop.apply_keys(row)
    assert settings.openai_api_key == payload.proxy
    assert settings.dadata_api_key == payload.dadata
    desktop.store_keys(desktop.KeysIn(clear_proxy=True), u, session)
    assert not settings.openai_api_key and settings.dadata_api_key


def test_price_and_manual_default(monkeypatch):
    monkeypatch.setattr(settings, "openai_base_url", "https://api.proxyapi.ru/v1")
    monkeypatch.setattr(settings, "usd_rub", 100)
    assert llm._price("openai/gpt-5.4-mini") == (2.3, 13.7)
    assert llm._price("openai/gpt-5.4-nano") == (.61, 3.8)
    assert CampaignIn(product="Бумага", region="Казань").autonomy == 0


def test_directory_and_redirects_never_requested():
    calls = []

    def handler(request):
        calls.append(request.url.host)
        return httpx.Response(302, headers={"location": "https://yandex.ru/maps/"})

    with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True) as client:
        for host in ["maps.yandex.ru", "2gis.ru", "www.avito.ru", "127.0.0.1", "shop.example.org"]:
            enrich(Candidate(name="example", website=host), client)
    assert calls == ["shop.example.org"]


def test_worker_reports_failed_model(session, monkeypatch, fake_llm):
    from app import worker
    u = make_user(session)
    c = make_campaign(session, u, status="searching")
    monkeypatch.setattr(worker, "configured_providers", lambda: [object()])
    def fail(*args):
        raise llm.LLMError("AI unavailable")
    fake_llm.responses["search_queries"] = fail
    worker.tick()
    session.refresh(c)
    assert c.status == "paused" and "баланс" in c.search_note


def test_unexpected_search_error_pauses_with_reason(session, monkeypatch, fake_llm):
    from app import worker
    u = make_user(session)
    c = make_campaign(session, u, status="searching")

    class Broken:
        name = "broken"

        def search(self, *args, **kwargs):
            return [Candidate(name="ПакОпт", website="pak.ru")]

    def crash(candidate):
        raise MemoryError("boom")  # not an httpx error

    monkeypatch.setattr(worker, "configured_providers", lambda: [Broken()])
    monkeypatch.setattr(worker, "enrich", crash)
    monkeypatch.setattr(agent, "ThreadPoolExecutor", None)  # make the search itself fail
    worker.tick()
    session.refresh(c)
    assert c.status == "paused" and "Искать ещё" in c.search_note
