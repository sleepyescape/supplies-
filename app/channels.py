"""Каналы связи с поставщиками.

- email (SMTP/IMAP почты пользователя) — основной, полностью автоматический;
- manual — ИИ готовит текст, пользователь отправляет сам одной кнопкой
  (ссылка открывает WhatsApp / Telegram с готовым сообщением), ответ вставляет в приложение.
  Так переписка идёт с его аккаунта по правилам мессенджеров, без серых рассылок.
"""
from __future__ import annotations

import email
import imaplib
import smtplib
import ssl
from dataclasses import dataclass
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr
from urllib.parse import quote

from .compliance import normalize_phone, strip_quoted_reply
from .models import User
from .security import decrypt


class ChannelError(RuntimeError):
    pass


def mail_configured(user: User) -> bool:
    return bool(user.smtp_host and user.mail_login and user.mail_password_enc)


def send_email(user: User, to: str, subject: str, body: str, in_reply_to: str = "") -> str:
    """Отправляет письмо, возвращает Message-ID."""
    if not mail_configured(user):
        raise ChannelError("Почта не подключена (Настройки → Почта)")
    msg = EmailMessage()
    sender_name = user.company_name or user.contact_name
    msg["From"] = f"{sender_name} <{user.mail_login}>" if sender_name else user.mail_login
    msg["To"] = to
    msg["Subject"] = subject
    domain = user.mail_login.split("@")[-1]
    msg_id = make_msgid(domain=domain)
    msg["Message-ID"] = msg_id
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    msg.set_content(body)
    password = decrypt(user.mail_password_enc)
    try:
        if user.smtp_port == 465:
            with smtplib.SMTP_SSL(user.smtp_host, 465, context=ssl.create_default_context(), timeout=30) as s:
                s.login(user.mail_login, password)
                s.send_message(msg)
        else:
            with smtplib.SMTP(user.smtp_host, user.smtp_port, timeout=30) as s:
                s.starttls(context=ssl.create_default_context())
                s.login(user.mail_login, password)
                s.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        raise ChannelError(f"Не удалось отправить письмо: {exc}") from exc
    return msg_id


@dataclass
class Incoming:
    sender: str
    subject: str
    body: str
    message_id: str
    in_reply_to: str


def _decode(value: str | None) -> str:
    return str(make_header(decode_header(value))) if value else ""


def _text_body(msg: email.message.Message) -> str:
    if msg.is_multipart():
        html = ""
        for part in msg.walk():
            if part.get_content_disposition() == "attachment":
                continue
            ctype = part.get_content_type()
            payload = part.get_payload(decode=True)
            if payload is None:
                continue
            text = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
            if ctype == "text/plain":
                return text
            if ctype == "text/html" and not html:
                html = text
        if html:
            from bs4 import BeautifulSoup

            return BeautifulSoup(html, "html.parser").get_text("\n")
        return ""
    payload = msg.get_payload(decode=True) or b""
    text = payload.decode(msg.get_content_charset() or "utf-8", errors="replace")
    if msg.get_content_type() == "text/html":
        from bs4 import BeautifulSoup

        return BeautifulSoup(text, "html.parser").get_text("\n")
    return text


def parse_incoming(raw: bytes) -> Incoming:
    msg = email.message_from_bytes(raw)
    return Incoming(
        sender=parseaddr(msg.get("From", ""))[1].lower(),
        subject=_decode(msg.get("Subject")),
        body=strip_quoted_reply(_text_body(msg)),
        message_id=(msg.get("Message-ID") or "").strip(),
        in_reply_to=(msg.get("In-Reply-To") or "").strip(),
    )


def fetch_new_emails(user: User, known_senders: set[str], known_ids: set[str] | None = None) -> list[Incoming]:
    """Забирает непрочитанные письма только от известных собеседников или в ответ на наши письма.
    Остальные письма не трогает (остаются непрочитанными)."""
    known_ids = known_ids or set()
    if not (user.imap_host and user.mail_login and user.mail_password_enc):
        return []
    out: list[Incoming] = []
    try:
        with imaplib.IMAP4_SSL(user.imap_host, user.imap_port, timeout=30) as imap:
            imap.login(user.mail_login, decrypt(user.mail_password_enc))
            imap.select("INBOX")
            _, data = imap.search(None, "UNSEEN")
            for num in (data[0] or b"").split()[-200:]:
                _, head = imap.fetch(num, "(BODY.PEEK[HEADER.FIELDS (FROM IN-REPLY-TO)])")
                header = head[0][1] if head and isinstance(head[0], tuple) else b""
                parsed = email.message_from_bytes(header)
                sender = parseaddr(parsed.get("From", ""))[1].lower()
                reply_to_id = (parsed.get("In-Reply-To") or "").strip()
                if sender not in known_senders and reply_to_id not in known_ids:
                    continue  # чужие письма оставляем непрочитанными
                _, msg_data = imap.fetch(num, "(RFC822)")
                if msg_data and isinstance(msg_data[0], tuple):
                    out.append(parse_incoming(msg_data[0][1]))
    except (imaplib.IMAP4.error, OSError) as exc:
        raise ChannelError(f"Не удалось прочитать почту: {exc}") from exc
    return out


def check_mail(user: User) -> str:
    """Проверка подключения почты из настроек."""
    try:
        with imaplib.IMAP4_SSL(user.imap_host, user.imap_port, timeout=20) as imap:
            imap.login(user.mail_login, decrypt(user.mail_password_enc))
    except (imaplib.IMAP4.error, OSError) as exc:
        raise ChannelError(f"IMAP: {exc}") from exc
    try:
        if user.smtp_port == 465:
            with smtplib.SMTP_SSL(user.smtp_host, 465, context=ssl.create_default_context(), timeout=20) as s:
                s.login(user.mail_login, decrypt(user.mail_password_enc))
        else:
            with smtplib.SMTP(user.smtp_host, user.smtp_port, timeout=20) as s:
                s.starttls(context=ssl.create_default_context())
                s.login(user.mail_login, decrypt(user.mail_password_enc))
    except (smtplib.SMTPException, OSError) as exc:
        raise ChannelError(f"SMTP: {exc}") from exc
    return "ok"


def manual_links(phone: str, whatsapp: str, telegram: str, text: str) -> dict[str, str]:
    """Ссылки «отправить самому» с готовым текстом."""
    links: dict[str, str] = {}
    wa = normalize_phone(whatsapp.split("wa.me/")[-1] if "wa.me/" in whatsapp else (whatsapp or phone))
    if len(wa) == 11:
        links["whatsapp"] = f"https://wa.me/{wa}?text={quote(text)}"
    if telegram:
        handle = telegram.rstrip("/").split("/")[-1].lstrip("@")
        if handle:
            links["telegram"] = f"https://t.me/{handle}"
    if phone:
        links["call"] = f"tel:+{normalize_phone(phone)}"
    return links
