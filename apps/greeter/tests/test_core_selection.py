"""Спецификация ядра SPEC-001: выборка именинников (критерии приёмки 1).

Поведение описано через публичный контракт birthday_bot.core — контрактные
тесты переживают полную переписку модуля (ADR-0001).
"""

from datetime import date

from birthday_bot.core import Selection, SheetRow, person_key, select_birthday_people

# 2026 — невисокосный, 2024 — високосный
NON_LEAP_28_FEB = date(2026, 2, 28)
LEAP_28_FEB = date(2024, 2, 28)
LEAP_29_FEB = date(2024, 2, 29)


def row(name: str, birth: str) -> SheetRow:
    return SheetRow(name=name, birth=birth)


def names_of(selection: Selection) -> list[str]:
    return [p.name for p in selection.people]


class TestParsing:
    def test_core_valid_row_parses(self) -> None:
        sel = select_birthday_people([row("Иван Иванов", "29.10.1981")], date(2026, 10, 29))
        assert [p.name for p in sel.people] == ["Иван Иванов"]
        assert sel.people[0].birth == date(1981, 10, 29)
        assert sel.people[0].birth_str == "29.10.1981"
        assert sel.warnings == ()

    def test_core_bad_format_warns(self) -> None:
        sel = select_birthday_people([row("Анна", "1.2.3")], date(2026, 2, 3))
        assert sel.people == ()
        assert [w.reason for w in sel.warnings] == ["bad_date_format"]

    def test_core_impossible_day_warns(self) -> None:
        sel = select_birthday_people([row("Анна", "31.04.1990")], date(2026, 4, 30))
        assert sel.people == ()
        assert [w.reason for w in sel.warnings] == ["impossible_date"]

    def test_core_impossible_numbers_warn(self) -> None:
        sel = select_birthday_people([row("Анна", "90.00.0001")], date(2026, 1, 1))
        assert sel.people == ()
        assert [w.reason for w in sel.warnings] == ["impossible_date"]

    def test_core_empty_name_warns(self) -> None:
        sel = select_birthday_people([row("   ", "29.10.1981")], date(2026, 10, 29))
        assert sel.people == ()
        assert [w.reason for w in sel.warnings] == ["empty_name"]


class TestDeduplication:
    def test_core_duplicate_row_keeps_one_person_and_warns(self) -> None:
        rows = [row("Иван Иванов", "29.10.1981"), row("иван иванов", "29.10.1981")]
        sel = select_birthday_people(rows, date(2026, 10, 29))
        assert [p.name for p in sel.people] == ["Иван Иванов"]  # первая строка, исходный регистр
        assert [w.reason for w in sel.warnings] == ["duplicate"]

    def test_core_same_name_different_date_is_not_duplicate(self) -> None:
        rows = [row("Иван Иванов", "29.10.1981"), row("Иван Иванов", "01.06.1990")]
        sel = select_birthday_people(rows, date(2026, 10, 29))
        assert [p.name for p in sel.people] == ["Иван Иванов"]
        assert sel.warnings == ()


class TestDayMatching:
    def test_core_year_is_ignored_for_matching(self) -> None:
        sel = select_birthday_people([row("Аня", "29.10.1981")], date(2026, 10, 29))
        assert names_of(sel) == ["Аня"]

    def test_core_other_days_no_match(self) -> None:
        sel = select_birthday_people([row("Аня", "29.10.1981")], date(2026, 10, 28))
        assert sel.people == ()
        assert sel.warnings == ()

    def test_core_multiple_birthday_people_keep_sheet_order(self) -> None:
        rows = [row("Боря", "29.10.1981"), row("Вера", "05.01.1970"), row("Аня", "29.10.1990")]
        sel = select_birthday_people(rows, date(2026, 10, 29))
        assert [p.name for p in sel.people] == ["Боря", "Аня"]


class TestLeapDayRule:
    def test_core_feb29_matches_feb28_in_non_leap_year(self) -> None:
        sel = select_birthday_people([row("Глеб", "29.02.1980")], NON_LEAP_28_FEB)
        assert names_of(sel) == ["Глеб"]

    def test_core_feb29_does_not_match_feb28_in_leap_year(self) -> None:
        sel = select_birthday_people([row("Глеб", "29.02.1980")], LEAP_28_FEB)
        assert sel.people == ()

    def test_core_feb29_matches_feb29_in_leap_year(self) -> None:
        sel = select_birthday_people([row("Глеб", "29.02.1980")], LEAP_29_FEB)
        assert names_of(sel) == ["Глеб"]

    def test_core_feb28_person_not_greeted_on_feb29(self) -> None:
        sel = select_birthday_people([row("Дана", "28.02.1980")], LEAP_29_FEB)
        assert sel.people == ()


class TestPersonKey:
    def test_core_key_is_lower_trimmed_name_and_date(self) -> None:
        assert person_key("  Иван Иванов ", "29.10.1981") == "иван иванов|29.10.1981"

    def test_core_key_stable_for_duplicates(self) -> None:
        assert person_key("АННА", "01.06.1990") == person_key("анна", "01.06.1990")
