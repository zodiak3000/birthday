"""Публичный контракт модуля apps/greeter (SPEC-001).

Наружу торчит только это (ADR-0001): типы ядра и функции выборки/текста.
"""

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

__all__ = [
    "DEFAULT_TEMPLATE",
    "Person",
    "Selection",
    "SheetRow",
    "Warning",
    "build_greeting",
    "person_key",
    "select_birthday_people",
]
