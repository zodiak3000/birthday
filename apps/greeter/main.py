"""SPEC-001: Telegram-бот поздравлений с днём рождения — весь код в одном файле.

Поток: BigQuery (Google-таблица как внешняя таблица people_sheet) → именинники
сегодня (строгий DD.MM.YYYY, дедуп, 29.02→28.02 в невисокосный) → одно сводное
сообщение в группу → отметка в sent_marks (повторный запуск в тот же день ничего
не шлёт). Вызывается Cloud Scheduler'ом (09:00 Moscow); чужих отсекает сама
платформа (функция приватная).

Тестуемость: process() получает зависимости параметрами (bq, send); handle() —
тонкая сборка боевого окружения, google-пакеты импортируются лениво.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import httpx

DEFAULT_TEMPLATE = "🎂 С днём рождения, {names}! Сегодня ваш день!"
_DATE_RE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")

Row = Mapping[str, Any]


class TelegramError(RuntimeError):
    """Сбой отправки; текст безопасен — без токена (URL Bot API его содержит)."""


class ConfigError(ValueError):
    """Не хватает переменных окружения; старт с полным списком проблем."""


@dataclass(frozen=True)
class Config:
    project: str
    dataset: str
    people_table: str
    sent_table: str
    fio_column: str
    birth_column: str
    chat_id: str
    bot_token: str
    template: str

    @property
    def people_id(self) -> str:
        return f"{self.project}.{self.dataset}.{self.people_table}"

    @property
    def sent_id(self) -> str:
        return f"{self.project}.{self.dataset}.{self.sent_table}"

    @staticmethod
    def from_env(source: Mapping[str, str] | None = None) -> Config:
        env = os.environ if source is None else source
        required = (
            "BQ_PROJECT", "BQ_DATASET", "PEOPLE_TABLE", "SENT_TABLE",
            "FIO_COLUMN", "BIRTH_COLUMN", "TELEGRAM_CHAT_ID", "TELEGRAM_BOT_TOKEN",
        )
        missing = [k for k in required if not env.get(k, "").strip()]
        if missing:
            raise ConfigError(f"Не заданы переменные окружения: {', '.join(missing)}")
        return Config(
            project=env["BQ_PROJECT"].strip(),
            dataset=env["BQ_DATASET"].strip(),
            people_table=env["PEOPLE_TABLE"].strip(),
            sent_table=env["SENT_TABLE"].strip(),
            fio_column=env["FIO_COLUMN"].strip(),
            birth_column=env["BIRTH_COLUMN"].strip(),
            chat_id=env["TELEGRAM_CHAT_ID"].strip(),
            bot_token=env["TELEGRAM_BOT_TOKEN"].strip(),
            template=env.get("GREETING_TEMPLATE", "").strip() or DEFAULT_TEMPLATE,
        )


# ── чистые функции (вся бизнес-логика) ───────────────────────────────────────


def person_key(name: str, birth: str) -> str:
    return f"{name.strip().lower()}|{birth.strip()}"


def parse_birth(value: str) -> date | None:
    m = _DATE_RE.match(value.strip())
    if m is None:
        return None
    try:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def is_birthday(birth: date, today: date) -> bool:
    if birth.month == today.month and birth.day == today.day:
        return True
    leap = today.year % 4 == 0 and (today.year % 100 != 0 or today.year % 400 == 0)
    return birth.month == 2 and birth.day == 29 and today.month == 2 and today.day == 28 and not leap


def greeting_text(names: Sequence[str], template: str) -> str:
    return template.format(names=", ".join(names))


def today_moscow() -> date:
    return datetime.now(ZoneInfo("Europe/Moscow")).date()


# ── внешний мир ───────────────────────────────────────────────────────────────


def send_telegram(token: str, chat_id: str, text: str, client: httpx.Client | None = None) -> None:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    own = client is None
    http = client if client is not None else httpx.Client(timeout=10.0)
    try:
        response = http.post(url, json={"chat_id": chat_id, "text": text})
        try:
            body = response.json()
        except ValueError:
            body = None
        ok = isinstance(body, dict) and body.get("ok") is True
        if not ok:
            description = body.get("description", "") if isinstance(body, dict) else ""
            raise TelegramError(f"Telegram отклонил sendMessage (HTTP {response.status_code}: {description})")
    except httpx.HTTPError:
        raise TelegramError("Telegram: запрос не выполнен") from None  # URL с токеном не протечёт
    finally:
        if own:
            http.close()


class BqLike(Protocol):
    """Минимум от BigQuery: два метода. В тестах — фейк с той же формой."""

    def query(self, sql: str, params: Mapping[str, object]) -> Sequence[Row]: ...

    def execute(self, sql: str, params: Mapping[str, object]) -> None: ...


class Bq:
    """Тонкая обёртка google-cloud-bigquery (в тестах заменяется фейком)."""

    def __init__(self, project: str) -> None:
        from google.cloud import bigquery

        self._client = bigquery.Client(project=project)
        self._bigquery = bigquery

    def _job(self, params: Mapping[str, object]) -> Any:
        query_parameters = []
        for name, value in params.items():
            if isinstance(value, list):
                query_parameters.append(self._bigquery.ArrayQueryParameter(name, "STRING", value))
            elif isinstance(value, date):
                query_parameters.append(self._bigquery.ScalarQueryParameter(name, "DATE", value))
            else:
                query_parameters.append(self._bigquery.ScalarQueryParameter(name, "STRING", str(value)))
        return self._bigquery.QueryJobConfig(query_parameters=query_parameters)

    def query(self, sql: str, params: Mapping[str, object]) -> list[Row]:
        rows = self._client.query(sql, job_config=self._job(params)).result()
        return [dict(zip(row.keys(), row.values())) for row in rows]

    def execute(self, sql: str, params: Mapping[str, object]) -> None:
        self._client.query(sql, job_config=self._job(params)).result()


# ── оркестрация ───────────────────────────────────────────────────────────────


def process(today: date, cfg: Config, bq: BqLike, send: Callable[[str, str, str], None]) -> tuple[str, tuple[str, ...], list[str]]:
    """Один прогон: (исход, отправленные ключи, warning'и). Идемпотентен в день."""
    warnings: list[str] = []
    rows = bq.query(f"SELECT `{cfg.fio_column}` AS fio, `{cfg.birth_column}` AS birth FROM `{cfg.people_id}`", {})

    seen: set[str] = set()
    to_greet: list[tuple[str, str]] = []
    for row in rows:
        name = str(row.get("fio") or "").strip()
        birth_str = str(row.get("birth") or "").strip()
        if not name:
            warnings.append(f"пропуск: пустое имя (строка: {birth_str!r})")
            continue
        birth = parse_birth(birth_str)
        if birth is None:
            warnings.append(f"пропуск: {name!r}, битая дата {birth_str!r}")
            continue
        key = person_key(name, birth_str)
        if key in seen:
            warnings.append(f"пропуск: дубликат {name!r}")
            continue
        seen.add(key)
        if is_birthday(birth, today):
            to_greet.append((key, name))

    if not to_greet:
        return "empty", (), warnings

    sent = bq.query(f"SELECT person_key FROM `{cfg.sent_id}` WHERE chat_id = @c AND sent_date = @d",
                    {"c": cfg.chat_id, "d": today})
    already = {str(row["person_key"]) for row in sent}
    fresh = [(key, name) for key, name in to_greet if key not in already]
    if not fresh:
        return "already", (), warnings

    send(cfg.bot_token, cfg.chat_id, greeting_text([name for _, name in fresh], cfg.template))

    bq.execute(
        f"INSERT INTO `{cfg.sent_id}` (chat_id, person_key, sent_date, sent_at) "
        "SELECT @c, k, @d, CURRENT_TIMESTAMP() FROM UNNEST(@keys) AS k",
        {"c": cfg.chat_id, "d": today, "keys": [key for key, _ in fresh]},
    )
    return "sent", tuple(key for key, _ in fresh), warnings


def log(level: str, message: str) -> None:
    print(json.dumps({"severity": level, "message": message}, ensure_ascii=False), file=sys.stdout)


def handle(request: Any = None) -> tuple[str, int]:
    """Точка входа Cloud Function: (body, status). Вызов защищён платформой."""
    try:
        cfg = Config.from_env()
        outcome, keys, warnings = process(today_moscow(), cfg, Bq(cfg.project), send_telegram)
        for warning in warnings:
            log("WARNING", warning)
    except TelegramError:
        log("ERROR", "сбой Telegram — sentMarks не записаны, повтор не создаст дубля")
        return "telegram failed", 502
    except Exception:  # noqa: BLE001 — boundary: любая ошибка → 500 без внутренностей
        log("ERROR", "внутренняя ошибка прогона")
        return "internal error", 500

    if outcome == "sent":
        log("INFO", f"поздравлено: {len(keys)}")
        return f"greeted {len(keys)}", 200
    log("INFO", f"ничего не отправлено: {outcome}")
    return "", 204
