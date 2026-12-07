"""Сбор публичных контактов и описания с сайта компании (главная + «Контакты»)."""
from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from ..compliance import EMAIL_RE, normalize_phone
from . import Candidate

USER_AGENT = "Mozilla/5.0 (compatible; SupplierSearchBot/1.0)"
CONTACT_HINTS = ("contact", "kontakt", "контакт", "about", "o-nas", "о-нас", "о компании")
PHONE_RE = re.compile(r"(?<!\d)(?:\+7|8)[\s\-(]*\d{3}[\s\-)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}(?!\d)")
BAD_EMAIL_PARTS = ("example.", "sentry", "wixpress", ".png", ".jpg", ".webp", "@2x", "domain.")


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    if url and not url.startswith(("http://", "https://")):
        url = "https://" + url
    return url


def extract(html: str, base_url: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    emails: list[str] = []
    phones: list[str] = []
    telegram = whatsapp = ""
    contact_links: list[str] = []

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        low = href.lower()
        if low.startswith("tel:"):
            phones.append(href[4:])
        elif low.startswith("mailto:"):
            emails.append(href[7:].split("?")[0])
        elif "t.me/" in low or "telegram.me/" in low:
            telegram = telegram or href
        elif "wa.me/" in low or "api.whatsapp.com" in low:
            whatsapp = whatsapp or href
        elif any(h in low or h in a.get_text(" ").lower() for h in CONTACT_HINTS):
            full = urljoin(base_url, href)
            if urlparse(full).netloc == urlparse(base_url).netloc:
                contact_links.append(full)

    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ")).strip()
    emails += EMAIL_RE.findall(text)
    phones += PHONE_RE.findall(text)
    clean_phones: list[str] = []
    for ph in phones:
        d = normalize_phone(ph)
        if len(d) == 11 and d.startswith("7") and d not in clean_phones:
            clean_phones.append(d)

    clean: list[str] = []
    for e in emails:
        e = e.strip().strip(".").lower()
        if e and e not in clean and not any(b in e for b in BAD_EMAIL_PARTS):
            clean.append(e)

    title = soup.title.get_text(strip=True) if soup.title else ""
    meta = soup.find("meta", attrs={"name": "description"})
    description = meta.get("content", "") if meta else ""
    return {
        "emails": clean,
        "phones": clean_phones,
        "telegram": telegram,
        "whatsapp": whatsapp,
        "contact_links": contact_links[:3],
        "about": f"{title}. {description}. {text[:1500]}".strip(". "),
    }


def is_mobile(phone: str) -> bool:
    d = normalize_phone(phone)
    return len(d) == 11 and d.startswith("79")


def pick_mobile(candidate: Candidate, phones: list[str]) -> Candidate:
    """Для MAX нужен мобильный: если основной номер городской, а мобильный нашёлся, ставим мобильный."""
    if is_mobile(candidate.phone):
        return candidate
    mobile = next((p for p in [*candidate.extra_phones, *phones] if is_mobile(p)), "")
    if mobile:
        old = candidate.phone
        candidate.phone = "+" + normalize_phone(mobile)
        if old:
            candidate.about = f"Городской телефон: {old}. {candidate.about}".strip()
    elif not candidate.phone and phones:
        candidate.phone = "+" + phones[0]
    return candidate


def enrich(candidate: Candidate, client: httpx.Client | None = None) -> Candidate:
    """Дополняет кандидата мобильным, почтой, мессенджерами и описанием с его сайта. Ошибки сайта не страшны."""
    url = normalize_url(candidate.website)
    if not url:
        return pick_mobile(candidate, [])
    client = client or httpx.Client(timeout=15, follow_redirects=True, headers={"User-Agent": USER_AGENT})
    try:
        resp = client.get(url)
        if resp.status_code >= 400 or "html" not in resp.headers.get("content-type", "html"):
            return pick_mobile(candidate, [])
        info = extract(resp.text, str(resp.url))

        def need_more() -> bool:
            return not info["emails"] or not (is_mobile(candidate.phone) or any(p.startswith("79") for p in info["phones"])
                                              or info["whatsapp"])

        if need_more():
            for link in info["contact_links"]:
                try:
                    sub = client.get(link)
                except httpx.HTTPError:
                    continue
                if sub.status_code < 400:
                    more = extract(sub.text, str(sub.url))
                    info["emails"] += more["emails"]
                    info["phones"] += [p for p in more["phones"] if p not in info["phones"]]
                    info["telegram"] = info["telegram"] or more["telegram"]
                    info["whatsapp"] = info["whatsapp"] or more["whatsapp"]
                    if not need_more():
                        break
    except httpx.HTTPError:
        return pick_mobile(candidate, [])

    candidate.email = candidate.email or (info["emails"][0] if info["emails"] else "")
    candidate.telegram = candidate.telegram or info["telegram"]
    candidate.whatsapp = candidate.whatsapp or info["whatsapp"]
    candidate.about = candidate.about or info["about"]
    return pick_mobile(candidate, info["phones"])
