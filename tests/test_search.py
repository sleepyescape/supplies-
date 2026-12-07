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
