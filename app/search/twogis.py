"""2ГИС Catalog API (ключ: https://dev.2gis.ru)."""
from __future__ import annotations

import httpx

from . import Candidate, SearchProvider

URL = "https://catalog.api.2gis.com/3.0/items"


class TwoGisProvider(SearchProvider):
    name = "2gis"

    def __init__(self, api_key: str, client: httpx.Client | None = None) -> None:
        self.api_key = api_key
        self.client = client or httpx.Client(timeout=20)

    def search(self, query: str, region: str, limit: int = 20) -> list[Candidate]:
        params = {
            "key": self.api_key,
            "q": f"{query} {region}",
            "type": "branch",
            "fields": "items.contact_groups,items.rubrics,items.full_address_name",
            "page_size": min(limit, 10),
        }
        resp = self.client.get(URL, params=params)
        resp.raise_for_status()
        return parse(resp.json())


def parse(data: dict) -> list[Candidate]:
    out: list[Candidate] = []
    for item in (data.get("result") or {}).get("items", []):
        if not item.get("name"):
            continue
        c = Candidate(
            name=item["name"],
            address=item.get("full_address_name") or item.get("address_name", ""),
            categories=", ".join(r.get("name", "") for r in item.get("rubrics", []) if r.get("name")),
            source="2gis",
            source_url=f"https://2gis.ru/firm/{item['id'].split('_')[0]}" if item.get("id") else "",
        )
        for group in item.get("contact_groups", []):
            for contact in group.get("contacts", []):
                kind, value = contact.get("type"), contact.get("value") or contact.get("text") or ""
                if kind == "phone" and not c.phone:
                    c.phone = contact.get("text") or value
                elif kind == "email" and not c.email:
                    c.email = value
                elif kind == "website" and not c.website:
                    c.website = contact.get("text") or value
                elif kind == "telegram" and not c.telegram:
                    c.telegram = value
                elif kind == "whatsapp" and not c.whatsapp:
                    c.whatsapp = value
        out.append(c)
    return out
