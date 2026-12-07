"""Публичный контракт модуля apps/greeter (SPEC-001).

Наружу торчит только это (ADR-0001): типы ядра, функции выборки/текста,
конфиг и слой хранения.
"""

from birthday_bot.config import Config, ConfigError
from birthday_bot.core import (
    DEFAULT_TEMPLATE,
    Person,
    Selection,
    SheetRow,
    Warning,
    build_greeting,
    person_key,
    select_birthday_people,
)
from birthday_bot.store import BirthdayStore, BqRunner

__all__ = [
    "DEFAULT_TEMPLATE",
    "BirthdayStore",
    "BqRunner",
    "Config",
    "ConfigError",
    "Person",
    "Selection",
    "SheetRow",
    "Warning",
    "build_greeting",
    "person_key",
    "select_birthday_people",
]
