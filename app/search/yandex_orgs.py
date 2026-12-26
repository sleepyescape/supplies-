"""Яндекс «Поиск по организациям» (API Геосаджеста/поиска по организациям).

Ключ: https://developer.tech.yandex.ru → «API поиска по организациям».
"""
from __future__ import annotations

import httpx

from . import Candidate, SearchProvider

URL = "https://search-maps.yandex.ru/v1/"


class YandexOrgsProvider(SearchProvider):
    name = "yandex"

    def __init__(self, api_key: str, client: httpx.Client | None = None) -> None:
        self.api_key = api_key
        self.client = client or httpx.Client(timeout=20)

    def search(self, query: str, region: str, limit: int = 20) -> list[Candidate]:
        params = {
            "apikey": self.api_key,
            "text": f"{query}, {region}",
            "type": "biz",
            "lang": "ru_RU",
            "results": min(limit, 50),
        }
        resp = self.client.get(URL, params=params)
        resp.raise_for_status()
        return parse(resp.json())


def parse(data: dict) -> list[Candidate]:
    out: list[Candidate] = []
    for feature in data.get("features", []):
        meta = (feature.get("properties") or {}).get("CompanyMetaData") or {}
        if not meta.get("name"):
            continue
        phones = [p.get("formatted", "") for p in meta.get("Phones", []) if p.get("formatted")]
        cats = ", ".join(c.get("name", "") for c in meta.get("Categories", []) if c.get("name"))
        org_id = meta.get("id", "")
        out.append(Candidate(
            name=meta["name"],
            address=meta.get("address", ""),
            phone=phones[0] if phones else "",
            extra_phones=phones[1:],
            website=meta.get("url", ""),
            categories=cats,
            source="yandex",
            source_url=f"https://yandex.ru/maps/org/{org_id}" if org_id else "",
        ))
    return out
