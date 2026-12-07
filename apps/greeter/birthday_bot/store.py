"""Слой BigQuery SPEC-001: здесь ВЕСЬ SQL модуля (раздел «Затронутые модули»).

Клиент Google изолирован протоколом BqRunner: store не импортирует google-пакеты,
адаптер под протокол строится на границе (main/config-слой 001.3). Тесты — fake.
Данные в SQL передаются только именованными параметрами (@chat, @sent_date, @keys);
идентификаторы таблиц/колонок приходят из Config, где провалидированы паттерном.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Protocol

from birthday_bot.config import Config
from birthday_bot.core import SheetRow

Row = Mapping[str, object]
Params = Mapping[str, object]


class BqRunner(Protocol):
    """Минимальная поверхность исполнения SQL (реализация — google-адаптер)."""

    def query(self, sql: str, params: Params) -> Sequence[Row]:
        """Прочитать строки результата SELECT."""
        ...

    def execute(self, sql: str, params: Params) -> None:
        """Выполнить запись без возврата строк."""
        ...


def _as_str(value: object) -> str:
    return "" if value is None else str(value)


class BirthdayStore:
    """Чтение имянинников и отметки sentMarks (онтология: sentMark)."""

    def __init__(self, runner: BqRunner, config: Config) -> None:
        self._runner = runner
        self._config = config

    def fetch_people(self) -> list[SheetRow]:
        """Все строки листа ответов: только значимые колонки, alias'ы fio/birth."""
        sql = (
            f"SELECT `{self._config.fio_column}` AS fio, "
            f"`{self._config.birth_column}` AS birth "
            f"FROM `{self._config.people_table_id}`"
        )
        rows = self._runner.query(sql, {})
        return [SheetRow(name=_as_str(row["fio"]), birth=_as_str(row["birth"])) for row in rows]

    def fetch_sent_keys(self, sent_date: date) -> set[str]:
        """personKey, уже поздравленные в нашем чате за эту дату (решение 14)."""
        sql = (
            f"SELECT person_key FROM `{self._config.sent_table_id}` "
            "WHERE chat_id = @chat AND sent_date = @sent_date"
        )
        rows = self._runner.query(sql, {"chat": self._config.chat_id, "sent_date": sent_date})
        return {_as_str(row["person_key"]) for row in rows}

    def mark_sent(self, keys: Sequence[str], sent_date: date) -> None:
        """Отметить поздравленных (решение 15: вызывается ПОСЛЕ успешной отправки)."""
        if not keys:
            return
        sql = (
            f"INSERT INTO `{self._config.sent_table_id}` "
            "(chat_id, person_key, sent_date, sent_at) "
            "SELECT @chat, k, @sent_date, CURRENT_TIMESTAMP() FROM UNNEST(@keys) AS k"
        )
        self._runner.execute(
            sql,
            {"chat": self._config.chat_id, "sent_date": sent_date, "keys": list(keys)},
        )
