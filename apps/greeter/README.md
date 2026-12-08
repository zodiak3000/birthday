# apps/greeter — Telegram-бот поздравлений с днём рождения (SPEC-001)

## Зачем

Раз в сутки (09:00 Moscow) читает список людей из Google-таблицы через BigQuery,
находит именинников дня и отправляет в Telegram-группу одно сводное поздравление.
Повторы в тот же день исключены отметками `sent_marks`.

## Как переписать модуль целиком (ADR-0001)

Спецификация = публичный контракт + тесты + этот README. Внутренности не читать.

- Контракт ядра: `birthday_bot/__init__.py` (`select_birthday_people`,
  `build_greeting`, `person_key`, `Greeter`, `Config`).
- Контрактные тесты: `tests/` (53 теста; red→green в истории git).
- Границы: ядро `birthday_bot/` не знает про GCP/сеть (test_core_purity);
  Google/HTTP живут в `main.py::build_deps()` и `wiring.py`.

## Запуск и проверки (без облака)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest            # все тесты
.venv/bin/python -m mypy && .venv/bin/python -m ruff check .
# на Windows без venv-бинарей: .venv\Scripts\python.exe -m pytest|ruff|mypy
```

## Переменные окружения функции (валидируются при старте, Config.from_env)

| Переменная | Пример | Смысл |
|---|---|---|
| `BQ_PROJECT` / `BQ_DATASET` | `myzendev` / `birthday` | где живут таблицы |
| `PEOPLE_TABLE` / `SENT_TABLE` | `people_sheet` / `sent_marks` | внешняя таблица листа / отметки |
| `FIO_COLUMN` / `BIRTH_COLUMN` | `string_field_1` / `string_field_7` | позиции колонок в connected sheet |
| `TELEGRAM_CHAT_ID` | `-1001234567890` | id группы (бот — её участник) |
| `TELEGRAM_TOKEN_SECRET_ID` | `projects/myzendev/secrets/bot-token/versions/latest` | Secret Manager, не env-значение |
| `OIDC_AUDIENCE` | URL функции | для проверки токена Scheduler'а |
| `OIDC_SA_EMAIL` | `greeter-sched@myzendev.iam...` | кому разрешён вызов (fail-closed) |
| `GREETING_TEMPLATE` | опц. | шаблон, `{names}`; дефолт в core.DEFAULT_TEMPLATE |

## Runbook владельцу

1. **Один раз:** `deploy.sh` из Cloud Shell/Linux: `BOT_TOKEN=... TELEGRAM_CHAT_ID=... bash apps/greeter/deploy.sh`
   (создаёт SA, секрет, `sent_marks`, функцию, scheduler `greeter-morning` 09:00 MSK).
2. **Риск легаси-таблицы:** `people_sheet` создана без соединения; если функция
   читает её пустой — расшарить гугл-таблицу на `bigquery-sessions-...@cloudservices.gserviceaccount.com`
   (агент BigQuery проекта) или пересоздать внешнюю таблицу с BigLake-соединением
   (docs/specs/001-runbook-bigquery.md, шаг 3).
3. **Стендовая приёмка 5:**
   ```bash
   TOK=$(gcloud auth print-identity-token)
   curl -s -H "Authorization: Bearer $TOK" "$URL"          # → 200/204, сообщение в группе
   curl -s -H "Authorization: Bearer $TOK" "$URL"          # повтор → 204, дубля нет
   bq query "SELECT COUNT(*) FROM \`myzendev.birthday.sent_marks\` WHERE sent_date=CURRENT_DATE('Europe/Moscow')"
   ```
   (curl от своего аккаунта пройдёт, если добавить его в `allowed_users` функции —
   либо зови через Cloud Scheduler `run`.)
4. **Живой cron (приёмка 6):** `gcloud scheduler jobs run greeter-morning` +
   `gcloud functions logs read greeter --gen2 --limit 50` (JSON, без секретов).
5. **Обновление таблицы людей** — просто правь гугл-таблицу: BigQuery читает лист
   при каждом запросе; ничего пересобирать не нужно.
