"""Спецификация SPEC-001: telegram-слой на httpx.MockTransport (без сети).

Контракт TelegramClient.send_message: успех — молча; ошибка Bot API/сети —
TelegramError, в тексте которого НЕТ токена (URL Bot API содержит токен —
утечка через str(exc) в логи запрещена, приёмка 3).
"""

import json
from collections.abc import Callable

import httpx
import pytest

from birthday_bot.telegram import TelegramClient, TelegramError

TOKEN = "123456789:SECRET-token-value-abc"


def make_client(handler: Callable[[httpx.Request], httpx.Response]) -> TelegramClient:
    return TelegramClient(token=TOKEN, client=httpx.Client(transport=httpx.MockTransport(handler)))


class TestSendSuccess:
    def test_telegram_posts_to_bot_api_with_payload(self) -> None:
        seen: dict[str, object] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["path"] = request.url.path
            seen["body"] = json.loads(request.content)
            return httpx.Response(200, json={"ok": True, "result": {}})

        make_client(handler).send_message("-100123", "С днём рождения!")
        assert seen["path"] == f"/bot{TOKEN}/sendMessage"
        assert seen["body"] == {"chat_id": "-100123", "text": "С днём рождения!"}


class TestSendFailure:
    def test_telegram_api_error_raises_without_token(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(400, json={"ok": False, "description": "chat not found"})

        with pytest.raises(TelegramError) as err:
            make_client(handler).send_message("-100", "текст")
        assert TOKEN not in str(err.value)
        assert "chat not found" in str(err.value)

    def test_telegram_server_error_raises(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(502, text="bad gateway")

        with pytest.raises(TelegramError) as err:
            make_client(handler).send_message("-100", "текст")
        assert TOKEN not in str(err.value)

    def test_telegram_network_error_raises_without_token(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused", request=request)

        with pytest.raises(TelegramError) as err:
            make_client(handler).send_message("-100", "текст")
        assert TOKEN not in str(err.value)

    def test_telegram_original_exception_not_chained_with_token(self) -> None:
        # httpx-исключение содержит URL с токеном; его repr не должен всплывать в chain
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("boom", request=request)

        with pytest.raises(TelegramError) as err:
            make_client(handler).send_message("-100", "текст")
        assert TOKEN not in repr(err.value.__cause__)
