# RUNBOOK SPEC-001: настройка BigQuery (проект myzendev, dataset birthday)

Одноразовые шаги человека. Порядок важен. Все SQL — в BigQuery Studio консоли
(создать соединение — через UI, дальше SQL).

Дано: проект `myzendev`, dataset `birthday`,
таблица-ответов Формы:
`https://docs.google.com/spreadsheets/d/1L5teoDncxfcfDe6yg50aLDx1xJhOND_U35coxalupow/edit#gid=152019810`

## 0. Проверить регион dataset

`myzendev.birthday` должен иметь регион (консоль: Overview dataset → Location).
Дальше везде `<REGION>` — подставь этот же (например `EU` или `US`). Соединение
обязано быть в том же регионе, что и dataset.

## 1. Соединение с Google Sheets (через UI)

1. BigQuery → слева **Explore connections / Connections** → **Create connection**.
2. Тип: **Google Sheets** (Cloud resource). Регион: `<REGION>`, имя: `sheets_connection`.
3. После создания скопируй **Service account ID** соединения (вида
   `bqcx-<номер>-<hash>@gcpbd-b<номер>-cx.iam.gserviceaccount.com`).

## 2. Доступ к таблице

Открой гугл-таблицу → «Настроить доступ» → добавь Service account ID из шага 1
как **Читатель**. Иначе таблица подключится пустой/с ошибкой.

## 3. Внешняя таблица поверх гугл-таблицы

**Фактически выполнено (2026-12-07) упрощённым синтаксисом без `WITH CONNECTION`
(легаси-источник GOOGLE_SHEETS, доступ через аккаунт BigQuery, отдельное соединение
и шаринг таблицы не понадобились):**

```sql
CREATE OR REPLACE EXTERNAL TABLE
  `myzendev.birthday.people_sheet`
OPTIONS (
  format = 'GOOGLE_SHEETS',
  skip_leading_rows = 1,
  uris = ['https://docs.google.com/spreadsheets/d/1L5teoDncxfcfDe6yg50aLDx1xJhOND_U35coxalupow/edit#gid=152019810']
);
```

Схема получилась позиционная (`string_field_0…N`) — см. шаг 4. Шаги 1–2
(соединение, шаринг) при таком способе **не требуются**; оставлены ниже на случай,
если легаси-путь Google когда-нибудь отключат и придётся мигрировать на BigLake.

Схема задаётся явно и позиционно: колонки идут по порядку листа (14 колонок формы,
«Дата рождения» — 8-я). Проверь порядок на шаге 4.

```sql
CREATE OR REPLACE EXTERNAL TABLE `myzendev.birthday.people_sheet`
WITH CONNECTION `myzendev.birthday.sheets_connection`
OPTIONS (
  format = 'GOOGLE_SHEETS',
  skip_leading_rows = 1,
  uris = ['https://docs.google.com/spreadsheets/d/1L5teoDncxfcfDe6yg50aLDx1xJhOND_U35coxalupow/edit#gid=152019810']
);
```

⚠️ Явная колонки-схема для GOOGLE_SHEETS в BQ не задаётся в DDL — имена получатся из
заголовков автоматически. Имена кириллических заголовков BigQuery транслитерирует,
поэтому читать будем **по позициям и фактическим именам** — увидим на шаге 4.

## 4. Проверка подключения (обязательно)

```sql
SELECT * FROM `myzendev.birthday.people_sheet` LIMIT 10;
```

**Фактический результат (выполнено 2026-12-07):** имена колонок позиционные —
`string_field_1` = Ф.И.О., `string_field_7` = дата рождения (Google Sheets-коннектор
не транслировал заголовки в имена). Это канон для нас: env `FIO_COLUMN=string_field_1`,
`BIRTH_COLUMN=string_field_7`. Строка-заголовок, если попала в данные, отсекается
валидацией бота (её дата не проходит `^\d{2}\.\d{2}\.\d{4}$`).
Если вместо данных пустота/ошибка — вернись к шагу 2.

## 5. Таблица sentMarks (уже поздравлены)

```sql
CREATE TABLE IF NOT EXISTS `myzendev.birthday.sent_marks` (
  chat_id    STRING NOT NULL,
  person_key STRING NOT NULL,
  sent_date  DATE   NOT NULL,
  sent_at    TIMESTAMP NOT NULL
);
```

## 6. Отладочный запрос: именинники заданной даты

Строгий `DD.MM.YYYY`, дедуп по personKey, правило 29.02 (в невисокосный — 28.02).
Колонки каноничны (шаг 4): `string_field_1` — Ф.И.О., `string_field_7` — дата.

> ⚠️ Дата цели — **ровно одно место**: `DECLARE target` (в консольном редакторе
> запускать весь скрипт целиком). Проверено 2026-12-07: запрос возвращает
> именинников; ~9 строк таблицы имеют пустую дату — это штатные warning'и бота
> (приёмка 1), при желании владельцу стоит почистить их в таблице.

```sql
DECLARE target DATE DEFAULT CURRENT_DATE('Europe/Moscow');

WITH parsed AS (
  SELECT
    LOWER(TRIM(string_field_1)) AS person_key,
    TRIM(string_field_1)        AS fio,
    TRIM(string_field_7)        AS birth_str,
    SAFE.PARSE_DATE('%d.%m.%Y', TRIM(string_field_7)) AS birth
  FROM `myzendev.birthday.people_sheet`
  WHERE string_field_1 IS NOT NULL
    AND TRIM(string_field_1) != ''
    AND REGEXP_CONTAINS(TRIM(string_field_7), r'^\d{2}\.\d{2}\.\d{4}$')
),
valid AS (
  SELECT * FROM parsed WHERE birth IS NOT NULL   -- отсекает 31.04 и т.п.
)
SELECT DISTINCT person_key, fio, birth_str
FROM valid
WHERE (
    EXTRACT(DAY FROM birth)   = EXTRACT(DAY FROM target)
    AND EXTRACT(MONTH FROM birth) = EXTRACT(MONTH FROM target)
  )
  OR (
    birth_str = '29.02'
    AND EXTRACT(MONTH FROM target) = 2 AND EXTRACT(DAY FROM target) = 28
    -- target в невисокосном году: 29.02 не parsится → именинника 29.02 зовём 28.02
    AND SAFE.PARSE_DATE('%d.%m.%Y', CONCAT('29.02.', CAST(EXTRACT(YEAR FROM target) AS STRING))) IS NULL
  )
ORDER BY fio;
```

## 7. Проверка идемпотентности (рука бота/ручной прогон)

```sql
-- кто уже поздравлен сегодня в чате
SELECT person_key FROM `myzendev.birthday.sent_marks`
WHERE chat_id = @chat_id AND sent_date = DATE '2026-12-09';

-- отметить поздравленными (бот делает так)
INSERT INTO `myzendev.birthday.sent_marks` (chat_id, person_key, sent_date, sent_at)
VALUES ('-1001234567890', 'иван иванов|12.05.1990', DATE '2026-12-09', CURRENT_TIMESTAMP());
```

## Что дальше (не здесь)

Права сервисного аккаунта функции, deploy.sh, Cloud Scheduler — подзадача 001.4
спеки. Токен бота и chat_id — туда же (Secret Manager, env).
