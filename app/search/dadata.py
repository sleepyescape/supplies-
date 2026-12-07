"""DaData «Организация по названию»: данные ЕГРЮЛ/ЕГРИП (ФНС).

Бесплатный тариф — 10 000 запросов в сутки, нужен ключ (регистрация на dadata.ru → Профиль → API).
Даёт действующие компании с адресом, ИНН и видом деятельности (ОКВЭД). Телефонов и почты на бесплатном
тарифе нет: их потом ищем в OpenStreetMap и на сайте компании.
"""
from __future__ import annotations

import httpx

from . import Candidate, SearchProvider

URL = "https://suggestions.dadata.ru/suggestions/api/4_1/rs/suggest/party"


class DaDataProvider(SearchProvider):
    name = "dadata"

    def __init__(self, api_key: str, client: httpx.Client | None = None) -> None:
        self.api_key = api_key
        self.client = client or httpx.Client(timeout=20)

    def search(self, query: str, region: str, limit: int = 20) -> list[Candidate]:
        body = {"query": query, "count": min(limit, 20), "status": ["ACTIVE"]}
        if region.strip():
            body["locations"] = [{"region": region.strip()}]
        resp = self.client.post(URL, json=body, headers={"Authorization": f"Token {self.api_key}",
                                                         "Accept": "application/json"})
        resp.raise_for_status()
        return parse(resp.json(), region)


def _first(items) -> str:
    for it in items or []:
        if isinstance(it, dict):
            v = it.get("value") or (it.get("data") or {}).get("source") or ""
            if v:
                return v
    return ""


def parse(data: dict, region: str = "") -> list[Candidate]:
    out: list[Candidate] = []
    for sug in (data or {}).get("suggestions", []) if isinstance(data, dict) else []:
        d = sug.get("data") or {}
        if (d.get("state") or {}).get("status") not in (None, "ACTIVE"):
            continue
        address = ((d.get("address") or {}).get("value")) or ""
        if region.strip() and address and region.strip().lower()[:5] not in address.lower():
            continue  # фильтр по региону на стороне DaData мог не сработать
        name = sug.get("value") or ((d.get("name") or {}).get("short_with_opf")) or ""
        if not name:
            continue
        inn, okved = d.get("inn") or "", d.get("okved") or ""
        about = "; ".join(x for x in (f"ИНН {inn}" if inn else "", f"ОКВЭД {okved}" if okved else "",
                                      ((d.get("management") or {}).get("post") or "")) if x)
        out.append(Candidate(
            name=name,
            address=address,
            phone=_first(d.get("phones")),
            email=_first(d.get("emails")),
            categories=f"ОКВЭД {okved}" if okved else "",
            about=about,
            source="dadata",
            source_url=f"https://www.rusprofile.ru/search?query={inn}" if inn else "",
        ))
    return out
