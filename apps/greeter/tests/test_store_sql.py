"""Спецификация SPEC-001 (приёмка 2): SQL-слой store.py на fake-клиенте.

Поведение: запрос имянинников, фильтрация sentMarks, вставка отметок.
Google-клиент изолирован протоколом BqRunner — тесты не требуют google-пакетов,
а модуль переписывается целиком по этому контракту (ADR-0001).
"""

from collections.abc import Mapping
from datetime import date

from birthday_bot.config import Config
from birthday_bot.store import BirthdayStore

SENT_DATE = date(2026, 12, 7)


class FakeRunner:
    """Записывает SQL и параметры, отдаёт заготовленные строки."""

    def __init__(self, rows: list[dict[str, object]] | None = None) -> None:
        self.queries: list[tuple[str, dict[str, object]]] = []
        self.executions: list[tuple[str, dict[str, object]]] = []
        self.rows = rows or []

    def query(self, sql: str, params: Mapping[str, object]) -> list[dict[str, object]]:
        self.queries.append((sql, dict(params)))
        return self.rows

    def execute(self, sql: str, params: Mapping[str, object]) -> None:
        self.executions.append((sql, dict(params)))


def make_config() -> Config:
    return Config(
        project="myzendev",
        dataset="birthday",
        people_table="people_sheet",
        sent_table="sent_marks",
        fio_column="string_field_1",
        birth_column="string_field_7",
        chat_id="-1001234567890",
        token_secret_id="projects/myzendev/secrets/bot-token/versions/latest",
    )


def make_store(runner: FakeRunner) -> BirthdayStore:
    return BirthdayStore(runner=runner, config=make_config())


class TestFetchPeople:
    def test_store_selects_configured_columns_from_people_table(self) -> None:
        runner = FakeRunner(rows=[{"fio": "Иван Иванов", "birth": "29.10.1981"}])
        people = make_store(runner).fetch_people()
        sql, params = runner.queries[0]
        assert "myzendev.birthday.people_sheet" in sql
        assert "string_field_1" in sql and "string_field_7" in sql
        assert params == {}
        assert [(p.name, p.birth) for p in people] == [("Иван Иванов", "29.10.1981")]

    def test_store_null_date_becomes_empty_string(self) -> None:
        runner = FakeRunner(rows=[{"fio": "Пустыкова", "birth": None}])
        people = make_store(runner).fetch_people()
        assert people[0].birth == ""

    def test_store_maps_all_rows(self) -> None:
        runner = FakeRunner(rows=[{"fio": "А", "birth": "01.01.1980"}] * 3)
        assert len(make_store(runner).fetch_people()) == 3


class TestSentKeys:
    def test_store_filters_sent_by_chat_and_date(self) -> None:
        runner = FakeRunner(rows=[{"person_key": "иван|29.10.1981"}])
        keys = make_store(runner).fetch_sent_keys(sent_date=SENT_DATE)
        sql, params = runner.queries[0]
        assert "myzendev.birthday.sent_marks" in sql
        assert "chat_id" in sql and "sent_date" in sql
        assert params == {"chat": "-1001234567890", "sent_date": SENT_DATE}
        assert keys == {"иван|29.10.1981"}

    def test_store_empty_result_is_empty_set(self) -> None:
        assert make_store(FakeRunner()).fetch_sent_keys(sent_date=SENT_DATE) == set()


class TestMarkSent:
    def test_store_marks_all_keys_in_one_statement(self) -> None:
        runner = FakeRunner()
        make_store(runner).mark_sent(["а|01.01.1980", "б|02.02.1981"], sent_date=SENT_DATE)
        assert len(runner.executions) == 1
        sql, params = runner.executions[0]
        assert "myzendev.birthday.sent_marks" in sql
        assert "UNNEST" in sql
        assert params == {
            "chat": "-1001234567890",
            "sent_date": SENT_DATE,
            "keys": ["а|01.01.1980", "б|02.02.1981"],
        }

    def test_store_no_keys_no_sql(self) -> None:
        runner = FakeRunner()
        make_store(runner).mark_sent([], sent_date=SENT_DATE)
        assert runner.executions == []
