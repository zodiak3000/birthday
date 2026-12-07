"""Чистота ядра (приёмка 4): core.py не знает про I/O.

Ядро переносимо на любую платформу (ADR-0002 «ядро переносится без изменений»),
поэтому ему запрещены сетевые/облачные/осевые импорты. Проверяем по AST —
тест не зависит от установленных пакетов.
"""

import ast
from pathlib import Path

CORE_PATH = Path(__file__).resolve().parents[1] / "birthday_bot" / "core.py"

ALLOWED_ROOTS = {"__future__", "collections", "dataclasses", "datetime", "re", "typing"}


def imported_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            roots.add(node.module.split(".")[0])
    return roots


def test_core_imports_are_side_effect_free() -> None:
    assert imported_roots(CORE_PATH) <= ALLOWED_ROOTS
