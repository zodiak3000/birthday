# Единая точка входа для человека, агента и CI.
# Имена целей СТАНДАРТНЫЕ для всех проектов (агент знает их без объяснений).
# Рецепты адаптируй под свой стек; имена не меняй.

PKG  ?= pnpm
ARGS ?=
URL  ?= http://localhost:3000

.PHONY: setup start test test-e2e lint fmt typecheck check build db-up db-migrate db-reset smoke

setup: ## зависимости + локальное окружение
	$(PKG) install
	cp -n .env.example .env 2>/dev/null || true
	@echo "TODO: docker compose up -d db, миграции — если нужны"

start: ## локальный запуск
	$(PKG) dev

test: ## юнит+интеграция; точечно: make test ARGS="auth"
	$(PKG) exec vitest run $(ARGS)

test-e2e: ## браузерные e2e
	$(PKG) exec playwright test $(ARGS)

lint:
	$(PKG) exec eslint .

fmt:
	$(PKG) exec prettier --write .

typecheck:
	$(PKG) exec tsc --noEmit

check: lint typecheck test ## ГЛАВНЫЙ ГЕЙТ — его гоняют агент, хуки и CI

build:
	$(PKG) build

db-up:
	docker compose up -d db

db-migrate:
	# TODO: замени на команду своих миграций (drizzle-kit migrate / prisma migrate deploy / ...)
	$(PKG) db:migrate

db-reset: ## ТОЛЬКО локальная БД
	docker compose down -v
	docker compose up -d db
	$(MAKE) db-migrate

smoke: ## смоук окружения: make smoke URL=https://staging.example.com
	curl -fsS $(URL)/healthz
