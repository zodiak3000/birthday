"""Оркестратор утренней отправки SPEC-001 (приёмка 3).

Композиция портов (store, sender) и ядра: ровно одно сообщение в день,
идемпотентность через sentMarks, порядок send→mark (решение 15), warning'и
битых строк не прерывают день (решение 10).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import Enum, auto
from typing import Protocol

from birthday_bot.config import Config
from birthday_bot.core import SheetRow, Warning, build_greeting, select_birthday_people


class RunOutcome(Enum):
    """Исход прогона; main маппит в HTTP-коды."""

    EMPTY = auto()  # именинников нет (в т.ч. пустая таблица) → ничего не слать
    ALREADY_SENT = auto()  # все поздравлены ранее → ничего не слать
    SENT = auto()  # отправлено и отмечено


@dataclass(frozen=True)
class GreeterResult:
    outcome: RunOutcome
    sent_keys: tuple[str, ...] = ()
    warnings: tuple[Warning, ...] = field(default=())


class PeopleStore(Protocol):
    """Порт чтения/отметки (реализация — BirthdayStore из store.py)."""

    def fetch_people(self) -> Sequence[SheetRow]: ...

    def fetch_sent_keys(self, sent_date: date) -> set[str]: ...

    def mark_sent(self, keys: Sequence[str], sent_date: date) -> None: ...


class MessageSender(Protocol):
    """Порт отправки (реализация — TelegramClient из telegram.py)."""

    def send_message(self, chat_id: str, text: str) -> None: ...


class Log(Protocol):
    """Порт структурного логирования: только безопасные строки, без секретов."""

    def warning(self, message: str) -> None: ...

    def error(self, message: str) -> None: ...


class Greeter:
    """Один прогон = одно возможное сводное поздравление (решение 8)."""

    def __init__(self, store: PeopleStore, sender: MessageSender, config: Config, log: Log) -> None:
        self._store = store
        self._sender = sender
        self._config = config
        self._log = log

    def run(self, today: date) -> GreeterResult:
        selection = select_birthday_people(self._store.fetch_people(), today)
        for warning in selection.warnings:
            self._log.warning(
                f"строка пропущена: name={warning.row_name!r} reason={warning.reason}"
            )

        if not selection.people:
            return GreeterResult(RunOutcome.EMPTY, warnings=selection.warnings)

        already = self._store.fetch_sent_keys(today)
        to_greet = [p for p in selection.people if p.key not in already]
        if not to_greet:
            return GreeterResult(RunOutcome.ALREADY_SENT, warnings=selection.warnings)

        text = build_greeting(to_greet, self._config.greeting_template)
        self._sender.send_message(self._config.chat_id, text)  # падение → mark НЕ выполнен
        keys = tuple(p.key for p in to_greet)
        self._store.mark_sent(keys, today)
        return GreeterResult(RunOutcome.SENT, sent_keys=keys, warnings=selection.warnings)
