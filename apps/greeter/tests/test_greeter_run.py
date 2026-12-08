"""Спецификация SPEC-001 (приёмка 3): оркестрация greeter — ровно одна отправка,
идемпотентность, порядок send→mark, безопасные логи.

store/sender — фейки на публичных контрактах; проверка композиции без Google/сети.
"""

from collections.abc import Sequence
from datetime import date

import pytest

from birthday_bot.config import Config
from birthday_bot.core import SheetRow
from birthday_bot.greeter import Greeter, RunOutcome
from birthday_bot.telegram import TelegramError

TODAY = date(2026, 12, 8)


class FakeStore:
    def __init__(self, people: list[SheetRow], sent: set[str] | None = None) -> None:
        self._people = people
        self._sent = sent or set()
        self.marked: list[list[str]] = []
        self.fetch_sent_called = False

    def fetch_people(self) -> list[SheetRow]:
        return self._people

    def fetch_sent_keys(self, sent_date: date) -> set[str]:
        self.fetch_sent_called = True
        return self._sent

    def mark_sent(self, keys: Sequence[str], sent_date: date) -> None:
        self.marked.append(list(keys))


class FakeSender:
    def __init__(self, error: Exception | None = None) -> None:
        self.sent: list[tuple[str, str]] = []
        self._error = error

    def send_message(self, chat_id: str, text: str) -> None:
        if self._error is not None:
            raise self._error
        self.sent.append((chat_id, text))


class FakeLog:
    def __init__(self) -> None:
        self.warnings: list[str] = []
        self.errors: list[str] = []

    def warning(self, message: str) -> None:
        self.warnings.append(message)

    def error(self, message: str) -> None:
        self.errors.append(message)


def make_config() -> Config:
    return Config(
        project="p",
        dataset="d",
        people_table="people_sheet",
        sent_table="sent_marks",
        fio_column="string_field_1",
        birth_column="string_field_7",
        chat_id="-1001234567890",
        token_secret_id="secret",
        greeting_template="С днём рождения, {names}!",
    )


def ivan() -> SheetRow:
    return SheetRow(name="Иван Иванов", birth="08.12.1981")


def maria() -> SheetRow:
    return SheetRow(name="Мария П.", birth="08.12.1990")


class TestHappyPath:
    def test_greeter_sends_once_and_marks(self) -> None:
        store, sender, log = FakeStore([ivan(), maria()]), FakeSender(), FakeLog()
        result = Greeter(store, sender, make_config(), log).run(TODAY)
        assert result.outcome is RunOutcome.SENT
        assert sender.sent == [("-1001234567890", "С днём рождения, Иван Иванов, Мария П.!")]
        assert store.marked == [["иван иванов|08.12.1981", "мария п.|08.12.1990"]]

    def test_greeter_excludes_already_sent(self) -> None:
        store = FakeStore([ivan(), maria()], sent={"иван иванов|08.12.1981"})
        sender = FakeSender()
        Greeter(store, sender, make_config(), FakeLog()).run(TODAY)
        assert sender.sent == [("-1001234567890", "С днём рождения, Мария П.!")]
        assert store.marked == [["мария п.|08.12.1990"]]


class TestNoSend:
    def test_greeter_empty_table_no_send_no_mark(self) -> None:
        store, sender, log = FakeStore([]), FakeSender(), FakeLog()
        result = Greeter(store, sender, make_config(), log).run(TODAY)
        assert result.outcome is RunOutcome.EMPTY
        assert sender.sent == []
        assert store.marked == []

    def test_greeter_all_already_sent_no_send_no_mark(self) -> None:
        store = FakeStore([ivan()], sent={"иван иванов|08.12.1981"})
        sender, log = FakeSender(), FakeLog()
        result = Greeter(store, sender, make_config(), log).run(TODAY)
        assert result.outcome is RunOutcome.ALREADY_SENT
        assert sender.sent == []
        assert store.marked == []


class TestOrderAndSafety:
    def test_greeter_marks_only_after_successful_send(self) -> None:
        store = FakeStore([ivan()])
        sender = FakeSender(error=TelegramError("telegram down"))
        with pytest.raises(TelegramError):
            Greeter(store, sender, make_config(), FakeLog()).run(TODAY)
        assert store.marked == []  # sentMarks не записаны при ошибке отправки

    def test_greeter_logs_warnings_for_bad_rows_without_interrupting(self) -> None:
        rows = [
            ivan(),
            SheetRow(name="Битый", birth="31.04.1990"),
            SheetRow(name="  ", birth="08.12.1990"),
        ]
        store, sender, log = FakeStore(rows), FakeSender(), FakeLog()
        result = Greeter(store, sender, make_config(), log).run(TODAY)
        assert result.outcome is RunOutcome.SENT  # валидный именинник всё равно поздравлен
        assert len(log.warnings) == 2

    def test_greeter_log_never_contains_token(self) -> None:
        store, sender, log = FakeStore([ivan()]), FakeSender(error=TelegramError("down")), FakeLog()
        with pytest.raises(TelegramError):
            Greeter(store, sender, make_config(), log).run(TODAY)
        assert all("secret" not in m.lower() for m in log.warnings + log.errors)
