"""OpenStreetMap (Nominatim): бесплатно и без ключа.

Правила сервиса: не чаще 1 запроса в секунду, с понятным User-Agent, без массовых выгрузок.
Покрытие по России слабее Яндекса и 2ГИС, поэтому контакты дополнительно берутся с сайтов компаний.
"""
from __future__ import annotations

import time

import httpx

from . import Candidate, SearchProvider

URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "Snabzhenets/1.0 (supplier search)"
# Объекты, которые могут быть компаниями (а не улицами, городами и т. п.)
BUSINESS_CLASSES = {"shop", "office", "craft", "amenity", "industrial", "man_made", "building", "landuse", "tourism"}
SKIP_TYPES = {"yes", "house", "residential", "apartments", "parking", "bench", "toilets", "waste_basket"}


class OsmProvider(SearchProvider):
    name = "osm"

    def __init__(self, url: str = URL, client: httpx.Client | None = None, min_interval: float = 1.1) -> None:
        self.url = url
        self.client = client or httpx.Client(timeout=25, headers={"User-Agent": USER_AGENT})
        self.min_interval = min_interval
        self._last = 0.0

    def _wait(self) -> None:
        delay = self._last + self.min_interval - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self._last = time.monotonic()

    def search(self, query: str, region: str, limit: int = 20) -> list[Candidate]:
        self._wait()
        params = {
            "q": f"{query}, {region}" if region else query,
            "format": "jsonv2",
            "extratags": 1,
            "addressdetails": 0,
            "accept-language": "ru",
            "countrycodes": "ru",
            "limit": min(limit, 40),
        }
        resp = self.client.get(self.url, params=params)
        resp.raise_for_status()
        return parse(resp.json())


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
