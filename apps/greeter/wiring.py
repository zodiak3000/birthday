"""GCP-адалтеры SPEC-001: только связывание, никакой бизнес-логики.

Импорты google ленивые — боевой код подключается внутри функций, тесты ядра и
точки входа живут без google-пакетов. OIDC верификатор fail-closed: нет настроек
или токен не сошёлся — False (никогда не «пропускаем на всякий случай»).
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

_MOSCOW = ZoneInfo("Europe/Moscow")


class StructLog:
    """Структурный JSON-лог в stdout (собирает Cloud Logging). Без секретов и PII."""

    def warning(self, message: str) -> None:
        self._emit("WARNING", message)

    def error(self, message: str) -> None:
        self._emit("ERROR", message)

    def info(self, message: str) -> None:
        self._emit("INFO", message)

    @staticmethod
    def _emit(level: str, message: str) -> None:
        print(
            json.dumps({"severity": level, "message": message}, ensure_ascii=False), file=sys.stdout
        )


def moscow_today() -> date:
    """Текущая дата в Europe/Moscow — единственный источник «сегодня» (решение 7)."""
    return datetime.now(_MOSCOW).date()


def google_secret_token(secret_id: str) -> str:
    """Токен бота из Secret Manager (секрет только в памяти процесса)."""
    from google.cloud import secretmanager

    response = secretmanager.SecretManagerServiceClient().access_secret_version(name=secret_id)
    return str(response.payload.data.decode("utf-8"))


def _query_parameters(params: Mapping[str, object]) -> list[Any]:
    from google.cloud import bigquery

    result: list[Any] = []
    for name, value in params.items():
        if isinstance(value, list):
            result.append(bigquery.ArrayQueryParameter(name, "STRING", value))
        elif isinstance(value, date):
            result.append(bigquery.ScalarQueryParameter(name, "DATE", value))
        else:
            result.append(bigquery.ScalarQueryParameter(name, "STRING", str(value)))
    return result


class GoogleBqRunner:
    """Адалтер BqRunner-протокола поверх google-cloud-bigquery."""

    def __init__(self, project: str) -> None:
        from google.cloud import bigquery

        self._client = bigquery.Client(project=project)

    def _run(self, sql: str, params: Mapping[str, object]) -> Any:
        from google.cloud import bigquery

        job_config = bigquery.QueryJobConfig(query_parameters=_query_parameters(params))
        return self._client.query(sql, job_config=job_config)

    def query(self, sql: str, params: Mapping[str, object]) -> Sequence[Mapping[str, object]]:
        return list(self._run(sql, params).result())

    def execute(self, sql: str, params: Mapping[str, object]) -> None:
        self._run(sql, params).result()


def build_oidc_verifier() -> Callable[[str | None], bool]:
    """Проверка OIDC-токена Cloud Scheduler: подпись, audience, email SA.

    Настройки из env: OIDC_AUDIENCE (URL функции), OIDC_SA_EMAIL (аккаунт
    Scheduler'а). Отсутствие любой — все вызовы отклоняются (fail-closed).
    """
    audience = os.environ.get("OIDC_AUDIENCE", "").strip()
    sa_email = os.environ.get("OIDC_SA_EMAIL", "").strip()

    def verify(authorization: str | None) -> bool:
        if (
            not audience
            or not sa_email
            or not authorization
            or not authorization.startswith("Bearer ")
        ):
            return False
        token = authorization.removeprefix("Bearer ").strip()
        try:
            from google.auth.transport.requests import Request as GoogleRequest
            from google.oauth2 import id_token

            claims = id_token.verify_token(GoogleRequest(), token, audience=audience)
        except Exception:  # noqa: BLE001 — boundary: любая ошибка верификации → отказ (fail-closed)
            return False
        return bool(claims.get("email") == sa_email)

    return verify
