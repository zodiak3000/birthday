"""Ядро домена SPEC-001: выборка именинников и текст поздравления.

Pure-логика без I/O (см. test_core_purity): вход — строки таблицы и дата,
выход — именованные типа. Переносимо между платформами без изменений (ADR-0002).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

DATE_RE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")

DEFAULT_TEMPLATE = "🎂 С днём рождения, {names}! Сегодня ваш день!"


@dataclass(frozen=True)
class SheetRow:
    """Сырая строка таблицы: только значимые для бота поля (онтология: sheetRow)."""

    name: str
    birth: str


@dataclass(frozen=True)
class Person:
    """Валидированный участник таблицы (онтология: person)."""

    key: str
    name: str
    birth: date
    birth_str: str


@dataclass(frozen=True)
class Warning:
    """Причина пропуска строки; логируется, но не прерывает день (решение 10)."""

    row_name: str
    reason: str  # empty_name | bad_date_format | impossible_date | duplicate


@dataclass(frozen=True)
class Selection:
    """Итог выборки (онтология: birthdayPeople + предупреждения)."""

    people: tuple[Person, ...]
    warnings: tuple[Warning, ...]


def person_key(name: str, birth_str: str) -> str:
    """Ключ дедупликации и sentMarks (онтология: personKey)."""
    return f"{name.strip().lower()}|{birth_str.strip()}"


def _is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _parse_date(birth_str: str) -> date | None:
    m = DATE_RE.match(birth_str)
    if m is None:
        return None
    try:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def _matches_today(birth: date, today: date) -> bool:
    if birth.month == today.month and birth.day == today.day:
        return True
    # 29.02 в невисокосный год поздравляем 28.02 (решение 6)
    return (
        birth.month == 2
        and birth.day == 29
        and today.month == 2
        and today.day == 28
        and not _is_leap(today.year)
    )


def select_birthday_people(rows: Sequence[SheetRow], today: date) -> Selection:
    """Разбор, валидация, дедуп и выборка именинников дня (приёмка 1)."""
    people: list[Person] = []
    warnings: list[Warning] = []
    seen: set[str] = set()

    for row in rows:
        name = row.name.strip()
        birth_str = row.birth.strip()
        if not name:
            warnings.append(Warning(row_name=row.name, reason="empty_name"))
            continue
        if DATE_RE.match(birth_str) is None:
            warnings.append(Warning(row_name=name, reason="bad_date_format"))
            continue
        parsed = _parse_date(birth_str)
        if parsed is None:
            warnings.append(Warning(row_name=name, reason="impossible_date"))
            continue
        key = person_key(name, birth_str)
        if key in seen:
            warnings.append(Warning(row_name=name, reason="duplicate"))
            continue
        seen.add(key)
        if _matches_today(parsed, today):
            people.append(Person(key=key, name=name, birth=parsed, birth_str=birth_str))

    return Selection(people=tuple(people), warnings=tuple(warnings))


def build_greeting(people: Sequence[Person], template: str = DEFAULT_TEMPLATE) -> str:
    """Одно сводное сообщение на день (решение 8): имена через запятую, без возраста."""
    return template.format(names=", ".join(p.name for p in people))
