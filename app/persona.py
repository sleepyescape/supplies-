"""Как ИИ представляется собеседникам. Выбирает пользователь (экран «Как представляться»).

Варианты:
- ai        — «ИИ-помощник по закупкам ООО Ромашка» (по умолчанию);
- assistant — «Помощник по закупкам ООО Ромашка» (без слова «ИИ»);
- employee  — от имени сотрудника: «Анна, менеджер по закупкам, ООО Ромашка»;
- custom    — свой текст представления и своя подпись.

В любом варианте: если собеседник прямо спросит, не бот ли он, ИИ отвечает честно,
а строка «ответьте „нет“ — больше не напишем» остаётся в подписи.
"""
from __future__ import annotations

from .compliance import OPT_OUT_FOOTER
from .models import User

STYLES = {
    "ai": {"name": "ИИ-помощник компании", "short": "«Я ИИ-помощник по закупкам компании…». Самый прозрачный вариант."},
    "assistant": {"name": "Помощник компании", "short": "«Я помощник по закупкам компании…», без слова «ИИ»."},
    "employee": {"name": "От имени сотрудника", "short": "Пишет от вашего имени и должности: «Анна, менеджер по закупкам»."},
    "custom": {"name": "Свой текст", "short": "Вы сами пишете, как представиться и какую поставить подпись."},
}


def _department(mode: str) -> str:
    return "по закупкам" if mode == "buy" else "отдела продаж"


def _default_position(mode: str) -> str:
    return "менеджер по закупкам" if mode == "buy" else "менеджер по продажам"


def _company(user: User) -> str:
    return user.company_name or "нашей компании"


def intro(user: User, mode: str) -> str:
    """Как представиться в первом сообщении (готовая фраза для ИИ)."""
    style = user.persona_style or "ai"
    company = _company(user)
    if style == "assistant":
        return f"помощник {_department(mode)} компании {company}"
    if style == "employee":
        name = user.persona_name or user.contact_name or "сотрудник"
        position = user.persona_position or _default_position(mode)
        return f"{name}, {position} компании {company}"
    if style == "custom" and user.persona_intro.strip():
        return user.persona_intro.strip()
    return f"ИИ-помощник {_department(mode)} компании {company}"


def identity_rules(user: User, mode: str) -> str:
    """Правило для промпта: от чьего имени писать."""
    style = user.persona_style or "ai"
    who = intro(user, mode)
    if style == "ai":
        rule = f"Ты пишешь от имени: {who}. Представляйся так в первом сообщении."
    else:
        rule = (f"Ты пишешь от имени: {who}. Представляйся только так, как здесь указано, "
                "и не добавляй сам, что ты ИИ.")
    return rule + (" Если собеседник прямо спросит, общается ли он с ботом или ИИ, ответь честно: "
                   "да, это ИИ-помощник, который ведёт переписку по поручению компании, "
                   "и при необходимости подключится сотрудник.")


def signature(user: User, mode: str = "buy") -> str:
    style = user.persona_style or "ai"
    company = _company(user)
    lines = ["", "—"]
    if style == "custom" and user.persona_signature.strip():
        lines.append(user.persona_signature.strip())
    elif style == "employee":
        name = user.persona_name or user.contact_name
        position = user.persona_position or _default_position(mode)
        lines.append(", ".join(x for x in (name, position) if x))
        lines.append(company)
        if user.contact_phone:
            lines.append(user.contact_phone)
    else:
        prefix = "ИИ-помощник" if style == "ai" else "Помощник"
        lines.append(f"{prefix} {_department(mode)} {company}")
        human = ", ".join(x for x in (user.contact_name, user.contact_phone) if x)
        if human:
            lines.append(f"Ответственный сотрудник: {human}")
    lines.append(OPT_OUT_FOOTER)
    return "\n".join(lines)


def preview(user: User, mode: str) -> dict:
    """Как примерно начнётся первое сообщение и какой будет подпись (для экрана настроек)."""
    style = user.persona_style or "ai"
    if style == "employee":
        name = user.persona_name or user.contact_name or "сотрудник"
        position = user.persona_position or _default_position(mode)
        greeting = f"Здравствуйте! Меня зовут {name}, я {position} компании {_company(user)}."
    elif style == "custom" and user.persona_intro.strip():
        greeting = f"Здравствуйте! {user.persona_intro.strip()}"
    else:
        greeting = f"Здравствуйте! Я {intro(user, mode)}."
    return {"greeting": greeting, "signature": signature(user, mode).strip()}
