# Журнал работы (внешняя память между сессиями)

Агент: читай в начале сессии; обновляй в конце и по /checkpoint.
Формат записи ниже. Старые записи сжимай в «Хронику» (одна строка на задачу).

## Текущее состояние
- Ветка: feat/001-birthday-greeter
- Спека: docs/specs/001-telegram-birthday-reminders.md (draft, ждёт ревью человека)
- Сделано: груминг SPEC-001; ADR-0002; BigQuery настроен владельцем: people_sheet
  (колонки string_field_1=Ф.И.О., string_field_7=дата), формат дат DD.MM.YYYY
  подтверждён живым SQL. **001.1 ГОТОВО**: ядро birthday_bot/core.py через TDD
  (21 тест красные→зелёные; ruff + mypy strict чисты) — выборка именинников,
  строгий DD.MM.YYYY, дедуп по personKey, правило 29.02, сводный текст;
  purity-тест запрещает ядру I/O-импорты
- В работе: —
- Следующие шаги: 1) создать sent_marks (runbook шаг 5), если ещё нет; 2) 001.2 —
  store.py (SQL к people_sheet/sent_marks) + config.py; 3) 001.3 — telegram.py +
  main.py; 4) 001.4 — деплой и стенд
- Риски / неизвестное: владелец подключил people_sheet легаси-синтаксисом (без
  соединения) — проверить при 001.4, что сервисный аккаунт ФУНКЦИИ тоже видит таблицу
  (иначе — шаринг таблицы на SA или миграция на BigLake-соединение, план в runbook шаг 3);
  проверить доступность api.telegram.org с GCP на 001.4
- Проверки: pytest 21 passed, ruff OK, mypy strict OK — 2026-12-07. На Windows без
  make: .venv/Scripts/python.exe -m pytest|ruff|mypy (make-цели — для CI/Linux)

## Хроника (сжатая история)
<!-- 2026-XX-XX · spec-001 · billing: подключены подписки, PR #12 смержен -->
