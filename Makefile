# Единая точка входа для человека, агента и CI.
# Имена целей СТАНДАРТНЫЕ для всех проектов (агент знает их без объяснений).
# Стек продукта — Python (ADR-0002); локально на Windows без make гоняй те же
# команды напрямую: .venv/Scripts/python.exe -m pytest|ruff|mypy.

PY   ?= .venv/bin/python
ARGS ?=
URL  ?= http://localhost:3000

.PHONY: setup start deploy test test-e2e lint fmt typecheck check build db-up db-migrate db-reset smoke

setup: ## зависимости + локальное окружение
	python3 -m venv .venv
	$(PY) -m pip install -r requirements-dev.txt

start: ## локального сервера нет — бот живёт в Cloud Functions (SPEC-001 001.4)
	@echo "n/a: запуск — gcloud functions call greeter (см. apps/greeter/README.md)"

deploy: ## деплой в GCP из Cloud Shell/Linux (BOT_TOKEN и TELEGRAM_CHAT_ID в env)
	bash apps/greeter/deploy.sh

test: ## юнит+интеграция; точечно: make test ARGS="core"
	$(PY) -m pytest -k "$(ARGS)"

test-e2e: ## e2e — появится с деплоем (SPEC-001 001.4, стендовые curl-проверки)
	@echo "n/a until 001.4"

lint:
	$(PY) -m ruff check .

fmt:
	$(PY) -m ruff format . && $(PY) -m ruff check --fix .

typecheck:
	$(PY) -m mypy

check: lint typecheck test ## ГЛАВНЫЙ ГЕЙТ — его гоняют агент, хуки и CI

build: ## артефакт — исходники функции; бинарной сборки нет (упаковку делает gcloud)
	@echo "ok: deploy packs sources directly (001.4)"

db-up:
	@echo "n/a: хранилище — BigQuery (проект myzendev), локальной БД нет"

db-migrate:
	@echo "n/a: DDL sent_marks — вручную по docs/specs/001-runbook-bigquery.md"

db-reset: ## ТОЛЬКО локальная БД
	@echo "n/a: BigQuery не сбрасывается этой целью (drop только по ADR + подтверждение)"

smoke: ## смоук окружения: make smoke URL=https://staging.example.com
	curl -fsS $(URL)/healthz
