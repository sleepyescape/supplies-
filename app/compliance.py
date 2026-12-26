"""Правила, которые соблюдаются в коде, а не только «по просьбе» к ИИ.

- отказ поставщика («не пишите», «отписаться») → больше не пишем никогда;
- договор, предоплата, звонок → решает человек;
- телефоны и почты не уходят в ИИ (минимизация персональных данных);
- лимит новых контактов в день.
"""
from __future__ import annotations

import re

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<!\w)(?:\+7|8|7)?[\s\-(]*\d{3}[\s\-)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}(?!\w)")

OPT_OUT_PATTERNS = [
    r"\bне\s+пиш", r"\bне\s+беспоко", r"\bотпиш", r"\bотписат", r"\bудалите\s+(мо|наш)",
    r"\bуберите\s+(мо|наш|нас)", r"\bспам\b", r"\bunsubscribe\b", r"\bstop\b", r"\bстоп\b",
    r"\bне\s+интересн", r"\bнеинтересн", r"\bне\s+актуальн", r"\bнет,?\s+спасибо",
]

HUMAN_PATTERNS = {
    "просят созвониться": r"\b(позвон|созвон|перезвон|звонок|звоните|наберите)",
    "речь о договоре": r"\bдоговор",
    "речь о предоплате или оплате": r"\b(предоплат|оплат|счёт|счет\b|счета\b|реквизит)",
    "просят встречу": r"\b(встреч|приезжайте|подъезжайте)",
}


def redact(text: str) -> str:
    """Убирает почты и телефоны перед отправкой текста в ИИ."""
    text = EMAIL_RE.sub("[почта]", text or "")
    return PHONE_RE.sub("[телефон]", text)


def is_opt_out(text: str) -> bool:
    low = (text or "").lower()
    return any(re.search(p, low) for p in OPT_OUT_PATTERNS)


def human_reasons(text: str) -> list[str]:
    low = (text or "").lower()
    return [reason for reason, p in HUMAN_PATTERNS.items() if re.search(p, low)]


def normalize_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 11 and digits[0] in "78":
        digits = "7" + digits[1:]
    elif len(digits) == 10:
        digits = "7" + digits
    return digits


def normalize_contact(value: str) -> str:
    value = (value or "").strip().lower()
    if "@" in value:
        return value
    return normalize_phone(value)


def strip_quoted_reply(text: str) -> str:
    """Оставляет только новый текст письма, без процитированной переписки."""
    out: list[str] = []
    for line in (text or "").splitlines():
        s = line.strip()
        if s.startswith(">"):
            break
        if re.match(r"^(-{2,}\s*original message|-{2,}\s*исходное сообщение|-{5,})", s, re.I):
            break
        if re.search(r"(wrote|пишет|написал\(а\)):\s*$", s, re.I) and len(s) < 200:
            break
        out.append(line)
    return "\n".join(out).strip()


OPT_OUT_FOOTER = "Если вам это неинтересно, ответьте «нет» — больше не напишем."
