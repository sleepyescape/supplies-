from app.search import twogis, yandex_orgs
from app.search.website import extract


def test_yandex_parse():
    data = {"features": [{"properties": {"CompanyMetaData": {
        "id": "123", "name": "ПакПром", "address": "Казань, ул. Мира, 1", "url": "https://pak.ru",
        "Phones": [{"formatted": "+7 (843) 200-00-00"}], "Categories": [{"name": "Упаковка"}]}}},
        {"properties": {}}]}
    out = yandex_orgs.parse(data)
    assert len(out) == 1
    assert out[0].name == "ПакПром" and out[0].phone.startswith("+7") and out[0].categories == "Упаковка"
    assert out[0].source_url.endswith("/123")


def test_twogis_parse():
    data = {"result": {"items": [{"id": "70000001_abc", "name": "Тара+", "full_address_name": "Казань",
        "rubrics": [{"name": "Тара"}], "contact_groups": [{"contacts": [
            {"type": "phone", "value": "+78430000000", "text": "+7 843 000-00-00"},
            {"type": "email", "value": "info@tara.ru"},
            {"type": "website", "value": "http://link", "text": "tara.ru"}]}]}]}}
    c = twogis.parse(data)[0]
    assert c.email == "info@tara.ru" and c.website == "tara.ru" and c.source_url == "https://2gis.ru/firm/70000001"


def test_website_extract():
    html = """<html><head><title>ПакПром</title><meta name="description" content="Производство пакетов"></head>
    <body><a href="mailto:sales@pak.ru">Почта</a><a href="https://t.me/pakprom">TG</a>
    <a href="/contacts">Контакты</a><p>Пишите: opt@pak.ru, logo@2x.png</p><script>var x='a@b.cd'</script></body></html>"""
    info = extract(html, "https://pak.ru/")
    assert info["emails"] == ["sales@pak.ru", "opt@pak.ru"]
    assert info["telegram"] == "https://t.me/pakprom"
    assert info["contact_links"] == ["https://pak.ru/contacts"]
    assert "Производство пакетов" in info["about"]


def test_osm_parse():
    from app.search import osm
    data = [
        {"osm_type": "node", "osm_id": 42, "category": "shop", "type": "wholesale", "name": "ПакОпт",
         "display_name": "ПакОпт, 5, улица Мира, Казань, Россия",
         "extratags": {"contact:phone": "+7 843 111-22-33;+7 900 000-00-00", "website": "https://pakopt.ru",
                       "contact:telegram": "@pakopt", "email": "opt@pakopt.ru"}},
        {"osm_type": "way", "osm_id": 1, "category": "highway", "type": "residential", "name": "улица Мира"},
        {"osm_type": "way", "osm_id": 2, "category": "building", "type": "yes", "name": "Дом"},
    ]
    out = osm.parse(data)
    assert len(out) == 1
    c = out[0]
    assert c.phone == "+7 843 111-22-33" and c.website == "https://pakopt.ru" and c.email == "opt@pakopt.ru"
    assert c.telegram == "https://t.me/pakopt" and c.address == "5, улица Мира, Казань, Россия"
    assert c.source == "osm" and c.source_url == "https://www.openstreetmap.org/node/42"
    assert osm.parse({"error": "x"}) == []


def test_osm_request():
    import httpx
    from app.search import osm
    seen = {}

    def handler(req):
        seen.update(dict(req.url.params))
        seen["ua"] = req.headers.get("user-agent")
        return httpx.Response(200, json=[])

    p = osm.OsmProvider(client=httpx.Client(transport=httpx.MockTransport(handler),
                                            headers={"User-Agent": osm.USER_AGENT}), min_interval=0)
    assert p.search("упаковка", "Казань") == []
    assert seen["q"] == "упаковка, Казань" and seen["extratags"] == "1" and seen["ua"] == osm.USER_AGENT


def test_overpass():
    from app.search import overpass
    assert overpass.stems("Бумажные стаканы оптом Казань", "Казань") == ["бумажн", "стака"]
    q = overpass.build_query(["стака"], 'Казань"', 20)
    assert 'area["name"="Казань"]' in q and '["shop"]["name"~"стака",i]' in q and "out center tags 20" in q
    data = {"elements": [
        {"type": "node", "id": 7, "tags": {"name": "ПакОпт", "shop": "wholesale", "phone": "+7 843 1",
                                          "addr:street": "Мира", "addr:housenumber": "5", "contact:website": "pak.ru"}},
        {"type": "way", "id": 8, "tags": {"shop": "kiosk"}}]}
    out = overpass.parse(data, "Казань")
    assert len(out) == 1 and out[0].address == "Казань, Мира 5" and out[0].website == "pak.ru"
    assert out[0].source_url == "https://www.openstreetmap.org/node/7"
    assert overpass.OverpassProvider(client=None).search("опт", "Казань") == []  # нечего искать — без запроса


def test_dadata():
    import httpx
    from app.search import dadata
    data = {"suggestions": [
        {"value": "ООО \"ПАКОПТ\"", "data": {"inn": "1655000000", "okved": "46.49", "state": {"status": "ACTIVE"},
                                           "address": {"value": "г Казань, ул Мира, д 5"}, "phones": None}},
        {"value": "ООО \"СТАРОЕ\"", "data": {"state": {"status": "LIQUIDATED"}, "address": {"value": "г Казань"}}},
        {"value": "ООО \"МОСКВА\"", "data": {"state": {"status": "ACTIVE"}, "address": {"value": "г Москва"}}}]}
    out = dadata.parse(data, "Казань")
    assert [c.name for c in out] == ['ООО "ПАКОПТ"'] and "ИНН 1655000000" in out[0].about
    seen = {}

    def handler(req):
        seen["auth"] = req.headers["authorization"]
        seen["body"] = req.content.decode()
        return httpx.Response(200, json=data)

    p = dadata.DaDataProvider("k", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert len(p.search("упаковка", "Казань")) == 1
    assert seen["auth"] == "Token k" and '"region"' in seen["body"]


def test_bulk_parse():
    from app.search.bulk import parse_bulk
    out = parse_bulk("ПакОпт, +7 (843) 111-22-33, pakopt.ru\n\nТара+; info@tara.ru; @tara_opt\n8 900 123 45 67")
    assert [c.name for c in out] == ["ПакОпт", "Тара+", "8 900 123 45 67"]
    assert out[0].phone == "+7 (843) 111-22-33" and out[0].website == "pakopt.ru"
    assert out[1].email == "info@tara.ru" and out[1].telegram == "https://t.me/tara_opt"


def test_website_mobile_for_max():
    import httpx
    from app.search import Candidate
    from app.search.website import enrich, extract
    info = extract('<a href="tel:+78432000000">офис</a><p>Отдел продаж: 8 (912) 345-67-89, ИНН 1655000000</p>',
                   "https://pak.ru/")
    assert info["phones"] == ["78432000000", "79123456789"]

    pages = {"/": '<a href="/contacts">Контакты</a><a href="mailto:a@pak.ru">a</a>',
             "/contacts": "<p>Менеджер: +7 999 111-22-33</p>"}

    def handler(req):
        return httpx.Response(200, html=pages.get(req.url.path, ""))

    c = enrich(Candidate(name="ПакОпт", phone="+7 (843) 200-00-00", website="pak.ru"),
               client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert c.phone == "+79991112233" and "Городской телефон: +7 (843) 200-00-00" in c.about
    assert c.email == "a@pak.ru"
    # без сайта — мобильный из дополнительных номеров карты
    c = enrich(Candidate(name="X", phone="+7 843 1", extra_phones=["+7 917 000-00-00"]))
    assert c.phone == "+79170000000"


def test_ai_search_uses_map_types(session, fake_llm):
    from app import agent
    from app.search import Candidate
    from tests.conftest import make_campaign, make_user
    calls = []

    class Map:
        name = "overpass"

        def search_tag(self, key, value, region, limit=20):
            calls.append((key, value, region))
            return [Candidate(name=f"Кофейня {value}", phone="+7 900 111 22 33")]

        def search(self, query, region, limit=20):
            calls.append(("q", query))
            return []

    fake_llm.responses["search_queries"] = {"queries": ["кофейня", "кафе"],
                                            "osm_tags": ["amenity=cafe", "shop=bakery", "bad tag", "x=y"]}
    fake_llm.responses["score"] = {"items": []}
    c = make_campaign(session, make_user(session))
    agent.run_search(session, c, fake_llm, [Map()])
    assert ("amenity", "cafe", c.region) in calls and ("shop", "bakery", c.region) in calls
    assert len([x for x in calls if x[0] == "q"]) == 2  # Overpass: только две фразы
    assert "OpenStreetMap (Overpass) — 2" in c.search_note
    assert agent.osm_tags(["amenity=cafe", "amenity=cafe", "shop=bakery; drop", 5]) == [("amenity", "cafe")]


def test_empty_search_says_what_to_try(session, fake_llm):
    from app import agent
    from tests.conftest import make_campaign, make_user

    class Empty:
        name = "osm"

        def search(self, *a, **k):
            return []

    c = make_campaign(session, make_user(session))
    agent.run_search(session, c, fake_llm, [Empty()])
    assert c.search_note.startswith("Ничего не нашлось") and "OpenStreetMap — 0" in c.search_note
