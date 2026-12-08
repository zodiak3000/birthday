# apps/greeter — Telegram-бот поздравлений с днём рождения (SPEC-001)

## Зачем

Раз в сутки (09:00 Moscow) читает список людей из Google-таблицы через BigQuery,
находит именинников дня и отправляет в Telegram-группу одно сводное поздравление.
Повторы в тот же день исключены отметками в таблице `sent_marks`.

## Структура (намеренно простая)

- `main.py` — весь код: разбор дат, выборка, отправка, отметки, точка входа.
- `tests/test_main.py` — поведение через `process()` на фейковом BigQuery.
- `deploy.sh` — деплой в GCP. Всё.

## Проверки (без облака)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest && .venv/bin/python -m mypy && .venv/bin/python -m ruff check .
# на Windows: .venv\Scripts\python.exe -m pytest|ruff|mypy
```

## Переменные окружения функции

| Переменная | Пример | Смысл |
|---|---|---|
| `BQ_PROJECT` / `BQ_DATASET` | `myzendev` / `birthday` | где живут таблицы |
| `PEOPLE_TABLE` / `SENT_TABLE` | `people_sheet` / `sent_marks` | лист людей / отметки «поздравлены» |
| `FIO_COLUMN` / `BIRTH_COLUMN` | `string_field_1` / `string_field_7` | колонки connected sheet |
| `TELEGRAM_CHAT_ID` | `-1001234567890` | id группы (бот — её участник) |
| `TELEGRAM_BOT_TOKEN` | `123:ABC…` | токен бота. Видим в настройках функции — осознанный компромисс |
| `GREETING_TEMPLATE` | опц. | шаблон с `{names}`; дефолт в коде |

## Запуск владельцем

1. Бот у @BotFather, добавлен в группу, известен `TELEGRAM_CHAT_ID`.
2. Из Cloud Shell/Linux: `BOT_TOKEN=... TELEGRAM_CHAT_ID=... make deploy`
   (создаст `sent_marks`, приватную функцию и cron `greeter-morning` 09:00 MSK).
3. Приёмка:
   ```bash
   gcloud scheduler jobs run greeter-morning     # → сообщение в группе
   gcloud scheduler jobs run greeter-morning     # повтор → дубля НЕТ
   gcloud functions logs read greeter --gen2 --limit 50   # JSON-лог, без секретов
   ```
4. Если таблица людей читается пустой — расшарь гугл-таблицу на BigQuery-агент
   проекта (`bigquery-sessions-…@cloudservices.gserviceaccount.com`) или пересоздай
   внешнюю таблицу через BigLake-соединение (docs/specs/001-runbook-bigquery.md, шаг 3).
5. Люди обновляются правкой гугл-таблицы — пересборка не нужна.
