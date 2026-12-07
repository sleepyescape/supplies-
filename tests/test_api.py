from fastapi.testclient import TestClient

from app.main import app
from app.models import Supplier
from app.db import SessionLocal


def client():
    return TestClient(app)


def test_full_flow(fake_llm):
    with client() as cl:
        assert cl.get("/").status_code == 200
        assert cl.get("/api/me").status_code == 401
        r = cl.post("/api/register", json={"email": "a@b.ru", "password": "secret1", "role": "supplier"})
        assert r.status_code == 400  # без согласия нельзя
        r = cl.post("/api/register", json={"email": "a@b.ru", "password": "secret1", "role": "supplier",
                                            "company_name": "Пекарня", "consent": True})
        assert r.status_code == 200 and r.json()["role"] == "supplier"

        meta = cl.get("/api/meta").json()
        assert set(meta["modes"]) == {"buy", "sell"} and len(meta["autonomy"]) == 4

        r = cl.post("/api/campaigns", json={"mode": "sell", "product": "Выпечка", "region": "Казань",
                                             "audience": "кофейни", "autonomy": 0, "limit_price": 50})
        assert r.status_code == 200
        cid = r.json()["id"]

        r = cl.post(f"/api/campaigns/{cid}/suppliers", json={"name": "Кофейня", "phone": "+7 900 111 22 33"})
        sid = r.json()["id"]
        r = cl.post(f"/api/campaigns/{cid}/suppliers/bulk",
                    json={"text": "Кофейня, +7 900 111 22 33\nЧайная, chai@mail.ru\nЧайная, chai@mail.ru"})
        assert r.json() == {"added": 1, "skipped": 2}

        # как представляться
        r = cl.put("/api/me/persona", json={"style": "employee"})
        assert r.status_code == 400  # без имени нельзя
        r = cl.put("/api/me/persona", json={"style": "employee", "name": "Олег", "position": "директор"})
        assert r.json()["persona"]["is_set"] and "Олег, директор" in r.json()["persona"]["preview"]["sell"]["signature"]
        pv = cl.post("/api/me/persona/preview", json={"style": "assistant"}).json()
        assert pv["sell"]["greeting"] == "Здравствуйте! Я помощник отдела продаж компании Пекарня."

        # агент готовит первое сообщение (мобильный → MAX, отправляет пользователь)
        from app import agent
        with SessionLocal() as s:
            c = s.get(Supplier, sid).campaign
            agent.outreach(s, c, fake_llm)

        sup = cl.get(f"/api/suppliers/{sid}").json()
        draft = sup["messages"][0]
        assert draft["status"] == "draft" and draft["channel"] == "manual"
        assert draft["max_phone"] == "+79001112233" and draft["links"]["max"]
        assert draft["links"]["whatsapp"].startswith("https://wa.me/79001112233?text=")
        assert "Олег, директор" in draft["body"]

        dash = cl.get("/api/dashboard").json()
        assert sid in [d["supplier_id"] for d in dash["drafts"]]

        assert cl.post(f"/api/messages/{draft['id']}/approve", json={"channel": "email"}).status_code == 400
        assert cl.post(f"/api/messages/{draft['id']}/approve", json={"channel": "max"}).status_code == 400
        r = cl.post(f"/api/messages/{draft['id']}/approve", json={"body": "Исправленный текст", "channel": "manual"})
        assert r.status_code == 200
        sup = r.json()
        assert sup["status"] == "contacted" and sup["messages"][0]["body"] == "Исправленный текст"

        # ответ из мессенджера вставлен вручную
        fake_llm.responses["reply"] = {"stage": "quoted", "offer": {"price": 60, "moq": "20 шт."},
                                       "reply": "Спасибо!", "summary": "Нужно 20 шт. по 60"}
        sup = cl.post(f"/api/suppliers/{sid}/incoming", json={"text": "Интересно, нужно 20 шт."}).json()
        assert sup["offer"]["moq"] == "20 шт." and sup["messages"][-1]["status"] == "draft"  # уровень 0

        sup = cl.post(f"/api/suppliers/{sid}/optout").json()
        assert sup["status"] == "declined"
        assert cl.post(f"/api/suppliers/{sid}/send", json={"text": "ещё раз"}).status_code == 400

        # чужие данные недоступны
        cl.post("/api/logout")
        cl.post("/api/register", json={"email": "c@d.ru", "password": "secret1", "consent": True})
        assert cl.get(f"/api/suppliers/{sid}").status_code == 404
        assert cl.get(f"/api/campaigns/{cid}").status_code == 404


def test_xss_safe_static():
    js = open("app/static/app.js", encoding="utf-8").read()
    assert "const esc" in js
