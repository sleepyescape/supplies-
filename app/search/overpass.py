"""OpenStreetMap через Overpass API: бесплатно, без ключа.

Ищет в границах региона организации (магазины, офисы, производства), в названии или описании
которых есть слова из запроса. Дополняет Nominatim: тот ищет по смыслу, этот — по всему региону.
Правила сервиса: разумная нагрузка, поэтому один запрос на поисковую фразу и таймаут.
"""
from __future__ import annotations

import re

import httpx

from . import Candidate, SearchProvider
from .osm import USER_AGENT, _tag, _telegram, category

URL = "https://overpass-api.de/api/interpreter"
# Слова, которые есть почти в любом запросе и ничего не говорят о товаре
STOP = {"оптом", "опт", "оптовый", "оптовые", "поставщик", "поставщики", "поставщиков", "производитель",
        "производители", "производство", "купить", "продажа", "магазин", "компания", "компании", "фирма",
        "недорого", "цена", "цены", "для", "под", "заказ", "россия", "город", "область", "край", "республика"}
KINDS = ("shop", "office", "craft", "industrial", "wholesale")


def stems(query: str, region: str = "") -> list[str]:
    """Основы слов запроса (без окончаний): «бумажные стаканы» → бумаж, стакан."""
    skip = STOP | {w.lower() for w in re.findall(r"[\wё]+", region)}
    out: list[str] = []
    for w in re.findall(r"[a-zа-яё]+", query.lower()):
        if len(w) < 4 or w in skip:
            continue
        stem = w[:6] if len(w) > 7 else w[: max(4, len(w) - 2)]
        if stem not in out:
            out.append(stem)
    return out[:4]


def build_query(words: list[str], region: str, limit: int, kind_tag=None) -> str:
    rx = "|".join(re.escape(w) for w in words)
    area = re.sub(r'["\\]', "", region.strip())
    if kind_tag:
        key, value = kind_tag
        return (f'[out:json][timeout:20];area["name"="{area}"]["boundary"="administrative"]->.r;'
                f'nwr(area.r)["{key}"="{value}"]["name"];out tags {int(limit)};')
    parts = []
    for kind in KINDS:
        sel = '["landuse"="industrial"]' if kind == "industrial" else f'["{kind}"]'
        for field in ("name", "description", "products"):
            parts.append(f'nwr(area.r){sel}["{field}"~"{rx}",i];')
    return (f'[out:json][timeout:25];area["name"="{area}"]["boundary"="administrative"]->.r;'
            f'({"".join(parts)});out center tags {int(limit)};')


class OverpassProvider(SearchProvider):
    name = "overpass"

    def __init__(self, url: str = URL, client: httpx.Client | None = None) -> None:
        self.url = url
        self.client = client or httpx.Client(timeout=40, headers={"User-Agent": USER_AGENT})

    def search_tag(self, key: str, value: str, region: str, limit: int = 20) -> list[Candidate]:
        """All named places of one OpenStreetMap type inside the region."""
        if not region.strip():
            return []
        resp = self.client.get(self.url, params={"data": build_query([], region, min(limit, 40), (key, value))})
        resp.raise_for_status()
        data = resp.json()
        if data.get("remark") and not data.get("elements"):
            raise ValueError("Overpass could not complete the query")
        return parse(data, region)

    def search(self, query: str, region: str, limit: int = 20) -> list[Candidate]:
        words = stems(query, region)
        tag = category(query)
        if not (words or tag) or not region.strip():
            return []
        params = {"data": build_query(words, region, min(limit, 40), tag)}
        resp = self.client.get(self.url, params=params) if tag else self.client.post(self.url, data=params)
        resp.raise_for_status()
        data = resp.json()
        if data.get("remark") and not data.get("elements"):
            raise ValueError("Overpass could not complete the query")
        return parse(data, region)


def parse(data: dict, region: str = "") -> list[Candidate]:
    out: list[Candidate] = []
    for el in (data or {}).get("elements", []) if isinstance(data, dict) else []:
        tags = el.get("tags") or {}
        name = (tags.get("name") or "").strip()
        if not name:
            continue
        street = " ".join(x for x in (tags.get("addr:street", ""), tags.get("addr:housenumber", "")) if x)
        city = tags.get("addr:city") or region
        kind = next((f"{k}: {tags[k]}" for k in ("shop", "office", "craft", "industrial") if tags.get(k)), "")
        out.append(Candidate(
            name=name,
            address=", ".join(x for x in (city, street) if x),
            phone=_tag(tags, "contact:phone", "phone", "contact:mobile", "mobile"),
            email=_tag(tags, "contact:email", "email"),
            website=_tag(tags, "contact:website", "website", "url"),
            telegram=_telegram(_tag(tags, "contact:telegram", "telegram")),
            whatsapp=_tag(tags, "contact:whatsapp", "whatsapp"),
            categories=", ".join(x for x in (kind.replace("_", " "), tags.get("products", "")) if x),
            about=tags.get("description", ""),
            source="osm",
            source_url=f"https://www.openstreetmap.org/{el.get('type')}/{el.get('id')}" if el.get("id") else "",
        ))
    return out
