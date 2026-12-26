"""MAX со своего номера через шлюз GREEN-API (green-api.com/max).

Пользователь подключает в личном кабинете GREEN-API свой аккаунт MAX (номер + SMS-код) и вводит
в настройках приложения ID инстанса и токен. Тогда сервис может:
- проверить, есть ли у номера MAX (checkAccount) и узнать chatId;
- написать первым (sendMessage);
- забирать входящие ответы из очереди (receiveNotification / deleteNotification).

Официальный бот MAX первым писать не может, поэтому используется именно аккаунт пользователя.
Правила MAX ограничивают массовые рассылки: лимиты и паузы между первыми сообщениями — в agent.py.
"""
from __future__ import annotations

from dataclasses import dataclass

import httpx

from .channels import ChannelError
from .models import User
from .security import decrypt

DEFAULT_HOST = "https://api.green-api.com/v3"


@dataclass
class IncomingMax:
    receipt_id: int
    chat_id: str
    text: str
    message_id: str


class MaxGateway:
    def __init__(self, id_instance: str, token: str, host: str = DEFAULT_HOST,
                 client: httpx.Client | None = None) -> None:
        self.id_instance = id_instance.strip()
        self.token = token.strip()
        self.host = (host or DEFAULT_HOST).rstrip("/")
        self.client = client or httpx.Client(timeout=40)

    def _url(self, method: str) -> str:
        return f"{self.host}/waInstance{self.id_instance}/{method}/{self.token}"

    def _call(self, http: str, method: str, json: dict | None = None, suffix: str = ""):
        try:
            resp = self.client.request(http, self._url(method) + suffix, json=json)
        except httpx.HTTPError as exc:
            raise ChannelError(f"MAX-шлюз недоступен: {exc}") from exc
        if resp.status_code == 401 or resp.status_code == 403:
            raise ChannelError("MAX-шлюз: неверный ID инстанса или токен")
        if resp.status_code == 466:
            raise ChannelError("MAX-шлюз: исчерпан лимит тарифа GREEN-API")
        if resp.status_code >= 400:
            raise ChannelError(f"MAX-шлюз: ошибка {resp.status_code} {resp.text[:200]}")
        if not resp.content or resp.text.strip() == "null":
            return None
        return resp.json()

    def state(self) -> str:
        data = self._call("GET", "getStateInstance") or {}
        return str(data.get("stateInstance", ""))

    def check_account(self, phone_digits: str) -> str | None:
        """chatId аккаунта MAX на этом номере или None, если MAX на номере нет."""
        data = self._call("POST", "checkAccount", {"phoneNumber": int(phone_digits)}) or {}
        exists = data.get("existsMax", data.get("exist", data.get("exists")))
        chat_id = data.get("chatId") or data.get("chat_id") or data.get("userId")
        if exists is False or not chat_id:
            return None
        return str(chat_id)

    def send(self, chat_id: str, text: str) -> str:
        data = self._call("POST", "sendMessage", {"chatId": chat_id, "message": text[:4000]}) or {}
        return str(data.get("idMessage", ""))

    def receive(self) -> IncomingMax | None | int:
        """Одно уведомление из очереди. IncomingMax — входящий текст; int — receiptId служебного
        уведомления (его надо просто удалить); None — очередь пуста."""
        data = self._call("GET", "receiveNotification")
        if not data:
            return None
        receipt = int(data.get("receiptId", 0))
        parsed = parse_notification(data.get("body") or {})
        if parsed is None:
            return receipt
        chat_id, text, msg_id = parsed
        return IncomingMax(receipt_id=receipt, chat_id=chat_id, text=text, message_id=msg_id)

    def delete(self, receipt_id: int) -> None:
        self._call("DELETE", "deleteNotification", suffix=f"/{receipt_id}")


def parse_notification(body: dict) -> tuple[str, str, str] | None:
    """Входящее текстовое сообщение из уведомления GREEN-API: (chatId, текст, idMessage)."""
    if body.get("typeWebhook") != "incomingMessageReceived":
        return None
    chat_id = str((body.get("senderData") or {}).get("chatId") or "")
    data = body.get("messageData") or {}
    text = ((data.get("textMessageData") or {}).get("textMessage")
            or (data.get("extendedTextMessageData") or {}).get("text") or "")
    if not chat_id or not text.strip():
        return None
    return chat_id, text.strip(), str(body.get("idMessage", ""))


def gateway_configured(user: User) -> bool:
    return bool(user.max_gw_instance and user.max_gw_token_enc)


def gateway_for(user: User) -> MaxGateway:
    if not gateway_configured(user):
        raise ChannelError("MAX не подключён (Настройки → MAX)")
    return MaxGateway(user.max_gw_instance, decrypt(user.max_gw_token_enc), user.max_gw_host or DEFAULT_HOST)
