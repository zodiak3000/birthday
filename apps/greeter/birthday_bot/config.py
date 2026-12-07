"""Конфиг из окружения SPEC-001 (решения 12/16).

Валидация на старте: нехватка или мусор в переменных — падение с полным
списком проблем до первого запроса. Имена таблиц/колонок — только валидные
идентификаторы BigQuery: они подставляются в SQL как идентификаторы (параметры
SQL не принимают идентификаторы), поэтому паттерн — граница безопасности.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass

from birthday_bot.core import DEFAULT_TEMPLATE

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# env-имена, без которых старт невозможен
_REQUIRED = (
    "BQ_PROJECT",
    "BQ_DATASET",
    "PEOPLE_TABLE",
    "SENT_TABLE",
    "FIO_COLUMN",
    "BIRTH_COLUMN",
    "TELEGRAM_CHAT_ID",
    "TELEGRAM_TOKEN_SECRET_ID",
)

# env-имя → поле Config, требующие валидного идентификатора BigQuery
_IDENTIFIER_FIELDS = {
    "BQ_PROJECT": "project",
    "BQ_DATASET": "dataset",
    "PEOPLE_TABLE": "people_table",
    "SENT_TABLE": "sent_table",
    "FIO_COLUMN": "fio_column",
    "BIRTH_COLUMN": "birth_column",
}


class ConfigError(ValueError):
    """Старт невозможен: в сообщении — все проблемы с понятными именами."""


@dataclass(frozen=True)
class Config:
    project: str
    dataset: str
    people_table: str
    sent_table: str
    fio_column: str
    birth_column: str
    chat_id: str
    token_secret_id: str
    greeting_template: str = DEFAULT_TEMPLATE

    @property
    def people_table_id(self) -> str:
        """Полное имя таблицы людей (project.dataset.table)."""
        return f"{self.project}.{self.dataset}.{self.people_table}"

    @property
    def sent_table_id(self) -> str:
        """Полное имя таблицы sentMarks."""
        return f"{self.project}.{self.dataset}.{self.sent_table}"

    @staticmethod
    def from_env(source: Mapping[str, str] | None = None) -> Config:
        env = os.environ if source is None else source

        missing = [name for name in _REQUIRED if not env.get(name, "").strip()]
        if missing:
            raise ConfigError(f"Не заданы переменные окружения: {', '.join(missing)}")

        values: dict[str, str] = {}
        for env_name, field in _IDENTIFIER_FIELDS.items():
            value = env[env_name].strip()
            if not _IDENTIFIER_RE.match(value):
                raise ConfigError(
                    f"{env_name} должно быть идентификатором BigQuery "
                    f"[A-Za-z_][A-Za-z0-9_]*, получено: {value!r}"
                )
            values[field] = value

        return Config(
            project=values["project"],
            dataset=values["dataset"],
            people_table=values["people_table"],
            sent_table=values["sent_table"],
            fio_column=values["fio_column"],
            birth_column=values["birth_column"],
            chat_id=env["TELEGRAM_CHAT_ID"].strip(),
            token_secret_id=env["TELEGRAM_TOKEN_SECRET_ID"].strip(),
            greeting_template=env.get("GREETING_TEMPLATE", "").strip() or DEFAULT_TEMPLATE,
        )
