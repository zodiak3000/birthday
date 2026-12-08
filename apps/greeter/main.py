"""HTTP-точка входа Cloud Function SPEC-001.

Cloud Scheduler вызывает по расписанию с OIDC-токеном; проверяем, что звонит
наш сервисный аккаунт, гоняем Greeter и маппим исход в код ответа:
403 чужой вызов · 204 некого слать · 200 отправили · 502 Telegram упал · 500 сбой.

Google-зависимости подключаются лениво в build_deps()/wiring — модуль импортируется
и тестируется без google-пакетов (тесты инжектят Deps с фейками).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol

from birthday_bot.greeter import Greeter, RunOutcome
from birthday_bot.telegram import TelegramError


class Request(Protocol):
    """Минимум от фреймворкового запроса: только read-only заголовки.

    Удовлетворяют и flask.EnvironHeaders, и обычный dict в тестах.
    """

    @property
    def headers(self) -> Mapping[str, str]: ...


def _auth_header(request: Request) -> str | None:
    return request.headers.get("Authorization")


@dataclass
class Deps:
    """Инжектируемые зависимости точки входа."""

    greeter: Greeter
    verify: Callable[[str | None], bool]
    today: Callable[[], date]
    log: Any


def handle(request: Request, deps: Deps | None = None) -> tuple[str, int]:
    """Возвращает (body, code) — контракт Flask-вью для Cloud Functions."""
    active = deps if deps is not None else build_deps()

    if not active.verify(_auth_header(request)):
        active.log.warning("отклонён вызов без валидного OIDC")
        return "forbidden", 403

    try:
        result = active.greeter.run(active.today())
    except TelegramError:
        active.log.error("сбой Telegram — sentMarks не записаны, день повторится")
        return "telegram failed", 502
    except Exception:  # noqa: BLE001 — boundary: любая внутренняя ошибка → 500, наружу без деталей
        active.log.error("внутренняя ошибка прогона")
        return "internal error", 500

    if result.outcome is RunOutcome.SENT:
        return f"greeted {len(result.sent_keys)}", 200
    return "", 204


def build_deps() -> Deps:
    """Боевая сборка зависимостей (только в Cloud Function)."""
    from birthday_bot.config import Config
    from birthday_bot.store import BirthdayStore
    from birthday_bot.telegram import TelegramClient
    from wiring import (
        GoogleBqRunner,
        StructLog,
        build_oidc_verifier,
        google_secret_token,
        moscow_today,
    )

    config = Config.from_env()
    log = StructLog()
    store = BirthdayStore(GoogleBqRunner(config.project), config)
    sender = TelegramClient(google_secret_token(config.token_secret_id))
    return Deps(
        greeter=Greeter(store, sender, config, log),
        verify=build_oidc_verifier(),
        today=moscow_today,
        log=log,
    )
