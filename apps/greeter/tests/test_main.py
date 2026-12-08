"""Тесты SPEC-001 для упрощённого main.py (один файл — вся логика).

Покрывают то же поведение, что принимались в спеке: строгий разбор дат,
дедуп, 29.02, выборка дня, ровно одна отправка, идемпотентность по sent_marks,
порядок send→mark, токен не утекает в текст ошибок.
"""

import json
from collections.abc import Callable, Mapping
from datetime import date

import httpx
import pytest

import main

TODAY = date(2026, 12, 8)


def make_cfg() -> main.Config:
    return main.Config(
        project="p",
        dataset="d",
        people_table="people_sheet",
        sent_table="sent_marks",
        fio_column="string_field_1",
        birth_column="string_field_7",
        chat_id="-100123",
        bot_token="TOKEN",
        template="С днём рождения, {names}!",
    )


class FakeBq:
    """Заменяет BigQuery: отдаёт заготовленные строки, пишет SQL-вызовы."""

    def __init__(self, people: list[dict[str, object]] | None = None, sent: list[dict[str, object]] | None = None) -> None:
        self.people = people or []
        self.sent = sent or []
        self.selects: list[tuple[str, dict[str, object]]] = []
        self.executed: list[tuple[str, dict[str, object]]] = []

    def query(self, sql: str, params: Mapping[str, object]) -> list[dict[str, object]]:
        self.selects.append((sql, dict(params)))
        return self.sent if "sent_marks" in sql else self.people

    def execute(self, sql: str, params: Mapping[str, object]) -> None:
        self.executed.append((sql, dict(params)))


class Recorder:
    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[tuple[str, str]] = []
        self._error = error

    def __call__(self, token: str, chat_id: str, text: str) -> None:
        if self._error:
            raise self._error
        self.calls.append((chat_id, text))


class TestParse:
    def test_valid(self) -> None:
        assert main.parse_birth("29.10.1981") == date(1981, 10, 29)

    def test_strict_format(self) -> None:
        assert main.parse_birth("1.2.3") is None
        assert main.parse_birth("29-10-1981") is None

    def test_impossible_days(self) -> None:
        assert main.parse_birth("31.04.1990") is None
        assert main.parse_birth("90.00.0001") is None

    def test_person_key_lower_trim(self) -> None:
        assert main.person_key("  Иван Иванов ", "29.10.1981") == "иван иванов|29.10.1981"


class TestBirthdayMatch:
    def test_year_ignored(self) -> None:
        assert main.is_birthday(date(1981, 12, 8), TODAY) is True

    def test_other_day(self) -> None:
        assert main.is_birthday(date(1981, 12, 7), TODAY) is False

    def test_feb29_on_feb28_non_leap(self) -> None:
        assert main.is_birthday(date(1980, 2, 29), date(2026, 2, 28)) is True

    def test_feb29_not_on_feb28_leap(self) -> None:
        assert main.is_birthday(date(1980, 2, 29), date(2024, 2, 28)) is False

    def test_feb29_on_feb29_leap(self) -> None:
        assert main.is_birthday(date(1980, 2, 29), date(2024, 2, 29)) is True

    def test_feb28_not_on_feb29(self) -> None:
        assert main.is_birthday(date(1980, 2, 28), date(2024, 2, 29)) is False


class TestGreeting:
    def test_names_joined(self) -> None:
        assert main.greeting_text(["Иван", "Мария"], "Т: {names}") == "Т: Иван, Мария"


class TestProcess:
    def test_sends_once_and_marks(self) -> None:
        bq = FakeBq(people=[
            {"fio": "Иван", "birth": "08.12.1981"},
            {"fio": "Мария", "birth": "08.12.1990"},
        ])
        send = Recorder()
        outcome, _keys, warnings = main.process(TODAY, make_cfg(), bq, send)
        assert outcome == "sent"
        assert send.calls == [("-100123", "С днём рождения, Иван, Мария!")]
        sql, params = bq.executed[0]
        assert "sent_marks" in sql and params["keys"] == ["иван|08.12.1981", "мария|08.12.1990"]
        assert warnings == []

    def test_dedup_same_person(self) -> None:
        bq = FakeBq(people=[
            {"fio": "Иван", "birth": "08.12.1981"},
            {"fio": "иван", "birth": "08.12.1981"},
        ])
        send = Recorder()
        _outcome, keys, _warnings = main.process(TODAY, make_cfg(), bq, send)
        assert keys == ("иван|08.12.1981",)
        assert send.calls == [("-100123", "С днём рождения, Иван!")]

    def test_bad_rows_skipped_valid_greeted(self) -> None:
        bq = FakeBq(people=[
            {"fio": "Иван", "birth": "08.12.1981"},
            {"fio": "Битый", "birth": "31.04.1990"},
            {"fio": "   ", "birth": "08.12.1990"},
        ])
        outcome, keys, warnings = main.process(TODAY, make_cfg(), bq, Recorder())
        assert outcome == "sent"
        assert keys == ("иван|08.12.1981",)
        assert len(warnings) == 2

    def test_empty_table(self) -> None:
        bq = FakeBq(people=[])
        send = Recorder()
        outcome, _keys, _ = main.process(TODAY, make_cfg(), bq, send)
        assert outcome == "empty"
        assert send.calls == [] and bq.executed == []

    def test_all_already_sent(self) -> None:
        bq = FakeBq(
            people=[{"fio": "Иван", "birth": "08.12.1981"}],
            sent=[{"person_key": "иван|08.12.1981"}],
        )
        send = Recorder()
        outcome, _, _ = main.process(TODAY, make_cfg(), bq, send)
        assert outcome == "already"
        assert send.calls == [] and bq.executed == []

    def test_partial_resend_skips_already_greeted(self) -> None:
        bq = FakeBq(
            people=[{"fio": "Иван", "birth": "08.12.1981"}, {"fio": "Мария", "birth": "08.12.1990"}],
            sent=[{"person_key": "иван|08.12.1981"}],
        )
        send = Recorder()
        main.process(TODAY, make_cfg(), bq, send)
        assert send.calls == [("-100123", "С днём рождения, Мария!")]

    def test_send_error_no_marks(self) -> None:
        bq = FakeBq(people=[{"fio": "Иван", "birth": "08.12.1981"}])
        with pytest.raises(main.TelegramError):
            main.process(TODAY, make_cfg(), bq, Recorder(error=main.TelegramError("down")))
        assert bq.executed == []

    def test_sent_query_filters_chat_and_date(self) -> None:
        bq = FakeBq(people=[{"fio": "Иван", "birth": "08.12.1981"}])
        main.process(TODAY, make_cfg(), bq, Recorder())
        sent_sql, sent_params = bq.selects[-1]
        assert "chat_id" in sent_sql and "sent_date" in sent_sql
        assert sent_params == {"c": "-100123", "d": TODAY}


class TestSendTelegram:
    TOKEN = "123456789:SECRET-abc"

    def _client(self, handler: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(handler))

    def test_posts_to_bot_api(self) -> None:
        seen: dict[str, object] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["path"] = request.url.path
            seen["body"] = json.loads(request.content)
            return httpx.Response(200, json={"ok": True})

        main.send_telegram(self.TOKEN, "-100", "текст", client=self._client(handler))
        assert seen["path"] == f"/bot{self.TOKEN}/sendMessage"
        assert seen["body"] == {"chat_id": "-100", "text": "текст"}

    def test_error_without_token_leak(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("boom", request=request)

        with pytest.raises(main.TelegramError) as err:
            main.send_telegram(self.TOKEN, "-100", "текст", client=self._client(handler))
        assert self.TOKEN not in str(err.value)
        assert self.TOKEN not in repr(err.value.__cause__)


_ENV = {
    "BQ_PROJECT": "myzendev",
    "BQ_DATASET": "birthday",
    "PEOPLE_TABLE": "people_sheet",
    "SENT_TABLE": "sent_marks",
    "FIO_COLUMN": "string_field_1",
    "BIRTH_COLUMN": "string_field_7",
    "TELEGRAM_CHAT_ID": "-100",
    "TELEGRAM_BOT_TOKEN": "t",
}


class TestConfig:
    def test_from_env(self) -> None:
        cfg = main.Config.from_env(_ENV)
        assert cfg.project == "myzendev" and cfg.bot_token == "t"

    def test_default_template(self) -> None:
        assert "{names}" in main.Config.from_env(_ENV).template

    def test_missing_vars_named(self) -> None:
        env = {k: v for k, v in _ENV.items() if k != "TELEGRAM_CHAT_ID"}
        with pytest.raises(main.ConfigError, match="TELEGRAM_CHAT_ID"):
            main.Config.from_env(env)
