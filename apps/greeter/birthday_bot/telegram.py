"""Telegram Bot API слой SPEC-001 (решения 8/15).

httpx; токен приходит готовым (Secret Manager читает wiring-слой на старте).
URL Bot API содержит токен, поэтому исходные httpx-исключения НЕ пробрасываются:
наружу — TelegramError с текстом без токена (приёмка 3).
"""

from __future__ import annotations

from typing import Any

import httpx

_TIMEOUT = httpx.Timeout(10.0, connect=5.0)


class TelegramError(RuntimeError):
    """Сбой отправки. Текст безопасен: без токена и PII (можно в логи)."""


class TelegramClient:
    """Озвучивает sendMessage; httpx-клиент инжектируется для тестов."""

    def __init__(self, token: str, client: httpx.Client | None = None) -> None:
        self._token = token
        self._client = client if client is not None else httpx.Client(timeout=_TIMEOUT)

    def send_message(self, chat_id: str, text: str) -> None:
        url = f"https://api.telegram.org/bot{self._token}/sendMessage"
        try:
            response = self._client.post(url, json={"chat_id": chat_id, "text": text})
        except httpx.HTTPError:
            # исходное исключение содержит URL с токеном — гасим цепочку
            raise TelegramError("Telegram: запрос не выполнен") from None
        if response.status_code >= 400 or not _ok(response):
            detail = _error_detail(response)
            raise TelegramError(
                f"Telegram отклонил sendMessage (HTTP {response.status_code}{detail})"
            )


def _error_detail(response: httpx.Response) -> str:
    """Безопасное описание от Bot API (description не содержит токена)."""
    try:
        payload: Any = response.json()
    except ValueError:
        return ""
    if isinstance(payload, dict) and isinstance(payload.get("description"), str):
        return f": {payload['description']}"
    return ""


def _ok(response: httpx.Response) -> bool:
    try:
        payload: Any = response.json()
    except ValueError:
        return False
    return isinstance(payload, dict) and payload.get("ok") is True
