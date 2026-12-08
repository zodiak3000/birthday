"""Спецификация SPEC-001: конфиг из env (решения 12/16, старт с понятной ошибкой)."""

import pytest

from birthday_bot.config import Config, ConfigError

VALID_ENV = {
    "BQ_PROJECT": "myzendev",
    "BQ_DATASET": "birthday",
    "PEOPLE_TABLE": "people_sheet",
    "SENT_TABLE": "sent_marks",
    "FIO_COLUMN": "string_field_1",
    "BIRTH_COLUMN": "string_field_7",
    "TELEGRAM_CHAT_ID": "-1001234567890",
    "TELEGRAM_TOKEN_SECRET_ID": "projects/myzendev/secrets/bot-token/versions/latest",
}


class TestConfigValid:
    def test_config_all_fields_from_env(self) -> None:
        cfg = Config.from_env(VALID_ENV)
        assert cfg.project == "myzendev"
        assert cfg.people_table == "people_sheet"
        assert cfg.fio_column == "string_field_1"
        assert cfg.chat_id == "-1001234567890"

    def test_config_default_greeting_template(self) -> None:
        assert "{names}" in Config.from_env(VALID_ENV).greeting_template

    def test_config_greeting_template_override(self) -> None:
        cfg = Config.from_env({**VALID_ENV, "GREETING_TEMPLATE": "С ДР: {names}"})
        assert cfg.greeting_template == "С ДР: {names}"


class TestConfigErrors:
    def test_config_missing_vars_listed(self) -> None:
        env = {k: v for k, v in VALID_ENV.items() if k not in ("BQ_DATASET", "FIO_COLUMN")}
        with pytest.raises(ConfigError) as err:
            Config.from_env(env)
        message = str(err.value)
        assert "BQ_DATASET" in message and "FIO_COLUMN" in message

    def test_config_identifier_rejects_injection(self) -> None:
        with pytest.raises(ConfigError, match="FIO_COLUMN"):
            Config.from_env({**VALID_ENV, "FIO_COLUMN": "a`; DROP TABLE x --"})

    def test_config_blank_value_counts_as_missing(self) -> None:
        with pytest.raises(ConfigError, match="TELEGRAM_CHAT_ID"):
            Config.from_env({**VALID_ENV, "TELEGRAM_CHAT_ID": "   "})
