"""Поиск поставщиков: карты (Яндекс, 2ГИС, OpenStreetMap) + сбор контактов с сайтов."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Candidate:
    name: str
    address: str = ""
    phone: str = ""
    email: str = ""
    website: str = ""
    telegram: str = ""
    whatsapp: str = ""
    categories: str = ""
    about: str = ""
    source: str = ""
    source_url: str = ""
    extra_phones: list[str] = field(default_factory=list)


class SearchProvider:
    name = "base"

    def search(self, query: str, region: str, limit: int = 20) -> list[Candidate]:
        raise NotImplementedError


def configured_providers() -> list[SearchProvider]:
    from ..config import settings
    from .osm import OsmProvider
    from .twogis import TwoGisProvider
    from .yandex_orgs import YandexOrgsProvider

    providers: list[SearchProvider] = []
    if settings.yandex_maps_api_key:
        providers.append(YandexOrgsProvider(settings.yandex_maps_api_key))
    if settings.twogis_api_key:
        providers.append(TwoGisProvider(settings.twogis_api_key))
    if settings.osm_search:  # бесплатно, без ключа
        providers.append(OsmProvider())
    return providers
