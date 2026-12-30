"""OpenStreetMap (Nominatim): бесплатно и без ключа.

Правила сервиса: не чаще 1 запроса в секунду, с понятным User-Agent, без массовых выгрузок.
Покрытие по России слабее Яндекса и 2ГИС, поэтому контакты дополнительно берутся с сайтов компаний.
"""
from __future__ import annotations

import threading
import time

import httpx

from . import Candidate, SearchProvider

URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "Snabzhenets/1.0 (supplier search)"
# Объекты, которые могут быть компаниями (а не улицами, городами и т. п.)
BUSINESS_CLASSES = {"shop", "office", "craft", "amenity", "industrial", "man_made", "building", "landuse", "tourism"}
SKIP_TYPES = {"yes", "house", "residential", "apartments", "parking", "bench", "toilets", "waste_basket"}


# Only exact, common business categories use Nominatim's special phrases.
# Send company names and other free-form queries unchanged.
CATEGORIES = {
    alias: (key, value)
    for key, value, aliases in (
        ("amenity", "cafe", ("кафе", "кофейня", "кофейни", "кафе и кофейни")),
        ("amenity", "restaurant", ("ресторан", "рестораны")),
        ("amenity", "fast_food", ("фастфуд", "фастфуды")),
        ("amenity", "pharmacy", ("аптека", "аптеки")),
        ("amenity", "clinic", ("клиника", "клиники")),
        ("amenity", "dentist", ("стоматология", "стоматологии")),
        ("shop", "bakery", ("пекарня", "пекарни", "булочная", "булочные")),
        ("shop", "confectionery", ("кондитерская", "кондитерские")),
        ("shop", "car_repair", ("автосервис", "автосервисы", "сто")),
        ("shop", "car_parts", ("автозапчасти", "магазины автозапчастей")),
        ("shop", "florist", ("цветы", "цветочные магазины")),
        ("shop", "supermarket", ("супермаркет", "супермаркеты")),
        ("shop", "furniture", ("мебель", "магазины мебели")),
        ("shop", "hairdresser", ("парикмахерская", "парикмахерские")),
        ("shop", "beauty", ("салон красоты", "салоны красоты")),
        ("tourism", "hotel", ("отель", "отели", "гостиница", "гостиницы")),
    )
    for alias in aliases
}


def category(query):
    return CATEGORIES.get(" ".join(query.casefold().split()))


# All campaigns on a laptop share the public service's rate limit.
_request_lock = threading.Lock()
_last_request = 0.0


class OsmProvider(SearchProvider):
    name = "osm"

    def __init__(self, url: str = URL, client: httpx.Client | None = None, min_interval: float = 1.1) -> None:
        self.url = url
        self.client = client or httpx.Client(timeout=25, headers={"User-Agent": USER_AGENT})
        self.min_interval = min_interval

        self._regions = {}

    def _get(self, params):
        global _last_request
        with _request_lock:
            delay = _last_request + self.min_interval - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            _last_request = time.monotonic()
            resp = self.client.get(self.url, params=params)
        resp.raise_for_status()
        return resp.json()

    def _bounds(self, region: str) -> str:
        # Without a bounding box, a name such as Казань also finds unrelated businesses called Казан.
        if region not in self._regions:
            places = self._get({"q": region, "format": "jsonv2", "countrycodes": "ru",
                                "limit": 1, "accept-language": "ru"})
            if not places or (places[0].get("category") or places[0].get("class")) not in {"place", "boundary"}:
                raise ValueError("Регион не найден")
            south, north, west, east = places[0]["boundingbox"]
            self._regions[region] = f"{west},{north},{east},{south}"
        return self._regions[region]

    def search_tag(self, key: str, value: str, region: str, limit: int = 20) -> list[Candidate]:
        """All places of one OpenStreetMap type (amenity=cafe…) inside the region."""
        if not region.strip():
            return []
        params = {"q": f"[{value}]", "format": "jsonv2", "extratags": 1, "addressdetails": 0,
                  "accept-language": "ru", "countrycodes": "ru", "limit": min(limit, 40),
                  "viewbox": self._bounds(region), "bounded": 1}
        return parse(self._get(params))

    def search(self, query: str, region: str, limit: int = 20) -> list[Candidate]:
        pair = category(query) if region else None
        text = f"[{pair[1]}]" if pair else (f"{query}, {region}" if region else query)
        params = {
            "q": text,
            "format": "jsonv2",
            "extratags": 1,
            "addressdetails": 0,
            "accept-language": "ru",
            "countrycodes": "ru",
            "limit": min(limit, 40),
        }
        if pair:
            params.update(viewbox=self._bounds(region), bounded=1)
        return parse(self._get(params))


def _tag(tags: dict, *names: str) -> str:
    for n in names:
        v = (tags.get(n) or "").strip()
        if v:
            return v.split(";")[0].strip()
    return ""


def _telegram(value: str) -> str:
    if not value:
        return ""
    if value.startswith("http"):
        return value
    return "https://t.me/" + value.lstrip("@")


def parse(data: list) -> list[Candidate]:
    out: list[Candidate] = []
    for item in data if isinstance(data, list) else []:
        cls, typ = item.get("category") or item.get("class") or "", item.get("type") or ""
        tags = item.get("extratags") or {}
        name = (item.get("name") or tags.get("name") or "").strip()
        if not name or cls not in BUSINESS_CLASSES or typ in SKIP_TYPES:
            continue
        osm_type, osm_id = item.get("osm_type"), item.get("osm_id")
        address = item.get("display_name") or ""
        if address.startswith(name + ", "):
            address = address[len(name) + 2:]
        out.append(Candidate(
            name=name,
            address=address,
            phone=_tag(tags, "contact:phone", "phone", "contact:mobile", "mobile"),
            email=_tag(tags, "contact:email", "email"),
            website=_tag(tags, "contact:website", "website", "url"),
            telegram=_telegram(_tag(tags, "contact:telegram", "telegram")),
            whatsapp=_tag(tags, "contact:whatsapp", "whatsapp"),
            categories=", ".join(x for x in (typ.replace("_", " "), tags.get("description", "")) if x),
            source="osm",
            source_url=f"https://www.openstreetmap.org/{osm_type}/{osm_id}" if osm_type and osm_id else "",
        ))
    return out
