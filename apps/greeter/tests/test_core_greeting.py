"""Спецификация ядра SPEC-001: текст поздравления (приёмка 1, решение 8/17)."""

from datetime import date

from birthday_bot.core import (
    DEFAULT_TEMPLATE,
    Person,
    SheetRow,
    build_greeting,
    select_birthday_people,
)


def person(name: str, birth_str: str = "29.10.1981") -> Person:
    return Person(
        key=f"{name.lower()}|{birth_str}",
        name=name,
        birth=date(1981, 10, 29),
        birth_str=birth_str,
    )


class TestBuildGreeting:
    def test_core_single_person_uses_template(self) -> None:
        text = build_greeting([person("Иван Иванов")], DEFAULT_TEMPLATE)
        assert text == "🎂 С днём рождения, Иван Иванов! Сегодня ваш день!"

    def test_core_multiple_people_joined_with_comma(self) -> None:
        text = build_greeting([person("Иван Иванов"), person("Мария Петрова")], DEFAULT_TEMPLATE)
        assert "Иван Иванов, Мария Петрова" in text

    def test_core_custom_template_respected(self) -> None:
        text = build_greeting([person("Иван Иванов")], "С ДР: {names}")
        assert text == "С ДР: Иван Иванов"

    def test_core_from_selection_end_to_end(self) -> None:
        rows = [
            SheetRow(name="Иван Иванов", birth="29.10.1981"),
            SheetRow(name="Мария П.", birth="29.10.1990"),
        ]
        sel = select_birthday_people(rows, date(2026, 10, 29))
        text = build_greeting(sel.people, DEFAULT_TEMPLATE)
        assert text == "🎂 С днём рождения, Иван Иванов, Мария П.! Сегодня ваш день!"
