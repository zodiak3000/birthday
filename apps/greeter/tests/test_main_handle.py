"""Спецификация SPEC-001 (приёмка 3): HTTP-точка входа Cloud Function.

Маппинг исходов в коды: 403 чужой вызов (OIDC), 204 некого слать,
200 отправили, 502 Telegram упал (sentMarks не записаны), 500 прочий сбой.
Реальные Google-зависимости за build_deps(); тесты инжектят фейки.
"""

from collections.abc import Callable
from datetime import date

from birthday_bot.config import Config
from birthday_bot.core import SheetRow
from birthday_bot.greeter import Greeter
from birthday_bot.telegram import TelegramError
from main import Deps, handle  # точка входа — на уровне apps/greeter (не в пакете)
from tests.test_greeter_run import FakeLog, FakeSender, FakeStore

TODAY = date(2026, 12, 8)


class FakeRequest:
    def __init__(self, headers: dict[str, str] | None = None) -> None:
        self.headers = headers or {}


def make_deps(
    store: FakeStore, sender: FakeSender, verify: Callable[[str | None], bool] | None = None
) -> Deps:
    log = FakeLog()
    config = Config(
        project="p",
        dataset="d",
        people_table="people_sheet",
        sent_table="sent_marks",
        fio_column="string_field_1",
        birth_column="string_field_7",
        chat_id="-100123",
        token_secret_id="secret",
    )
    return Deps(
        greeter=Greeter(store, sender, config, log),
        verify=verify if verify is not None else (lambda auth: True),
        today=lambda: TODAY,
        log=log,
    )


IVAN = SheetRow(name="Иван", birth="08.12.1981")


class TestAuthz:
    def test_main_rejects_request_without_valid_oidc(self) -> None:
        store, sender = FakeStore([IVAN]), FakeSender()
        _body, status = handle(FakeRequest(), deps=make_deps(store, sender, verify=lambda a: False))
        assert status == 403
        assert sender.sent == []

    def test_main_passes_authorization_header_to_verifier(self) -> None:
        seen: list[str | None] = []

        def record(auth: str | None) -> bool:
            seen.append(auth)
            return False

        deps = make_deps(FakeStore([]), FakeSender(), verify=record)
        handle(FakeRequest({"Authorization": "Bearer jwt"}), deps=deps)
        assert seen == ["Bearer jwt"]


class TestStatusMapping:
    def test_main_sent_returns_200_with_count(self) -> None:
        body, status = handle(FakeRequest(), deps=make_deps(FakeStore([IVAN]), FakeSender()))
        assert status == 200
        assert "1" in body

    def test_main_empty_returns_204_no_body(self) -> None:
        body, status = handle(FakeRequest(), deps=make_deps(FakeStore([]), FakeSender()))
        assert status == 204
        assert body == ""

    def test_main_all_already_sent_returns_204(self) -> None:
        store = FakeStore([IVAN], sent={"иван|08.12.1981"})
        body, status = handle(FakeRequest(), deps=make_deps(store, FakeSender()))
        assert status == 204
        assert body == ""

    def test_main_telegram_error_returns_502_without_marks(self) -> None:
        store = FakeStore([IVAN])
        sender = FakeSender(error=TelegramError("down"))
        deps = make_deps(store, sender)
        _body, status = handle(FakeRequest(), deps=deps)
        assert status == 502
        assert store.marked == []
        assert deps.log.errors  # ошибка залогирована

    def test_main_store_failure_returns_500(self) -> None:
        class BrokenStore(FakeStore):
            def fetch_people(self) -> list[SheetRow]:
                raise RuntimeError("bigquery down")

        body, status = handle(FakeRequest(), deps=make_deps(BrokenStore([]), FakeSender()))
        assert status == 500
        assert "bigquery" not in body  # внутренности наружу не утекают
