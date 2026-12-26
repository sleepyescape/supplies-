"""Список компаний, вставленный пользователем (из своих контактов, выставки, каталога).

Одна строка — одна компания: «Название, телефон, почта, сайт, @telegram» в любом порядке.
"""
from __future__ import annotations

import re

from ..compliance import EMAIL_RE
from . import Candidate

PHONE_RE = re.compile(r"(?:\+7|8|7)[\s\-()]*\d{3}[\s\-()]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}")
URL_RE = re.compile(r"(?:https?://)?(?:www\.)?[a-zа-я0-9-]+(?:\.[a-zа-я0-9-]+)*\.(?:ru|рф|com|su|net|org|pro|biz|info|online|shop|store)(?:/\S*)?", re.I)
TG_RE = re.compile(r"(?:https?://)?t\.me/[\w+]+|(?<![\w.])@[a-zA-Z][\w]{3,}")
MAX_LINES = 200


def parse_bulk(text: str) -> list[Candidate]:
    out: list[Candidate] = []
    for line in (text or "").splitlines()[:MAX_LINES]:
        rest = line.strip()
        if not rest:
            continue
        c = Candidate(name="", source="manual")
        if m := EMAIL_RE.search(rest):
            c.email = m.group(0).lower()
            rest = rest.replace(m.group(0), " ")
        if m := TG_RE.search(rest):
            tg = m.group(0)
            c.telegram = tg if "t.me/" in tg else "https://t.me/" + tg.lstrip("@")
            rest = rest.replace(tg, " ")
        if m := PHONE_RE.search(rest):
            c.phone = m.group(0).strip()
            rest = rest.replace(m.group(0), " ")
        if m := URL_RE.search(rest):
            c.website = m.group(0)
            rest = rest.replace(m.group(0), " ")
        name = re.sub(r"\s+", " ", re.sub(r"[;,|\t]+", " ", rest)).strip(" -—:.")
        c.name = name[:300] or c.website or c.email or c.phone
        if c.name:
            out.append(c)
    return out
