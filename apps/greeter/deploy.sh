#!/usr/bin/env bash
# Деплой SPEC-001 в Google Cloud (приёмки 5–6). Запускать из Cloud Shell/Linux
# с включённым gcloud. НЕ содержит секретов: токен бота берётся из env BOT_TOKEN.
#
# Требуемые переменные:
#   BOT_TOKEN         токен Telegram-бота от @BotFather (только в окружении запуска)
# Опциональные (дефолты под проект myzendev):
#   PROJECT REGION FUNCTION TELEGRAM_CHAT_ID GREETING_TEMPLATE
set -euo pipefail

PROJECT="${PROJECT:-myzendev}"
REGION="${REGION:-europe-west1}"
FUNCTION="${FUNCTION:-greeter}"
DATASET="birthday"
PEOPLE_TABLE="people_sheet"
SENT_TABLE="sent_marks"
FIO_COLUMN="string_field_1"
BIRTH_COLUMN="string_field_7"
CHAT_ID="${TELEGRAM_CHAT_ID:?задайте TELEGRAM_CHAT_ID (id группы, напр. -100123...)}"
: "${BOT_TOKEN:?задайте BOT_TOKEN в окружении (не в файле/истории)}"

gcloud config set project "$PROJECT" >/dev/null

FUNC_SA="greeter-fn"
SCHED_SA="greeter-sched"
FUNC_SA_EMAIL="${FUNC_SA}@${PROJECT}.iam.gserviceaccount.com"
SCHED_SA_EMAIL="${SCHED_SA}@${PROJECT}.iam.gserviceaccount.com"
SECRET_ID="bot-t…oken"
SECRET_RESOURCE="projects/${PROJECT}/secrets/${SECRET_ID}/versions/latest"

echo "→ сервисные аккаунты"
gcloud iam service-accounts create "$FUNC_SA" --display-name "Birthday greeter function" || true
gcloud iam service-accounts create "$SCHED_SA" --display-name "Birthday greeter scheduler" || true

echo "→ роли функции (BigQuery + Secret Manager)"
gcloud projects add-iam-policy-binding "$PROJECT" \
  --member="serviceAccount:${FUNC_SA_EMAIL}" --role="roles/bigquery.jobUser" --condition=None >/dev/null
gcloud projects add-iam-policy-binding "$PROJECT" \
  --member="serviceAccount:${FUNC_SA_EMAIL}" --role="roles/secretmanager.secretAccessor" --condition=None >/dev/null
# dataEditor на датасете — точечно, не по всему проекту
gcloud bigquery datasets update-iam "$DATASET" \
  --add-iam="user:serviceAccount:${FUNC_SA_EMAIL}:WRITER" 2>/dev/null || \
  echo "  (датасет ${DATASET}: выдать WRITER вручную, если команда недоступна)"

echo "→ секрет токена бота"
printf '%s' "$BOT_TOKEN" | gcloud secrets create "$SECRET_ID" --data-file=- 2>/dev/null || \
  printf '%s' "$BOT_TOKEN" | gcloud secrets versions add "$SECRET_ID" --data-file=-

echo "→ таблица sent_marks (DDL по runbook шаг 5)"
bq query --use_legacy_sql=false --nouse_cache \
  "CREATE TABLE IF NOT EXISTS \`${PROJECT}.${DATASET}.${SENT_TABLE}\` (chat_id STRING NOT NULL, person_key STRING NOT NULL, sent_date DATE NOT NULL, sent_at TIMESTAMP NOT NULL);"

echo "→ деплой функции (python312, entry handle)"
gcloud functions deploy "$FUNCTION" \
  --gen2 --runtime=python312 --region="$REGION" --entry-point=handle \
  --source=apps/greeter --trigger-http --no-allow-unauthenticated \
  --service-account="$FUNC_SA_EMAIL" --timeout=120s --memory=256MB \
  --set-env-vars="BQ_PROJECT=${PROJECT},BQ_DATASET=${DATASET},PEOPLE_TABLE=${PEOPLE_TABLE},SENT_TABLE=${SENT_TABLE},FIO_COLUMN=${FIO_COLUMN},BIRTH_COLUMN=${BIRTH_COLUMN},TELEGRAM_CHAT_ID=${CHAT_ID},TELEGRAM_TOKEN_SECRET_ID=${SECRET_RESOURCE},OIDC_SA_EMAIL=${SCHED_SA_EMAIL}" \
  ${GREETING_TEMPLATE:+--set-env-vars="GREETING_TEMPLATE=${GREETING_TEMPLATE}"}

URL="$(gcloud functions describe "$FUNCTION" --gen2 --region="$REGION" --format='value(serviceConfig.uri)')"
echo "→ функция: $URL"

echo "→ audience функции в env (после создания URL известен)"
gcloud functions deploy "$FUNCTION" \
  --gen2 --runtime=python312 --region="$REGION" --entry-point=handle \
  --source=apps/greeter --trigger-http --no-allow-unauthenticated \
  --service-account="$FUNC_SA_EMAIL" --timeout=120s --memory=256MB \
  --set-env-vars="BQ_PROJECT=${PROJECT},BQ_DATASET=${DATASET},PEOPLE_TABLE=${PEOPLE_TABLE},SENT_TABLE=${SENT_TABLE},FIO_COLUMN=${FIO_COLUMN},BIRTH_COLUMN=${BIRTH_COLUMN},TELEGRAM_CHAT_ID=${CHAT_ID},TELEGRAM_TOKEN_SECRET_ID=${SECRET_RESOURCE},OIDC_SA_EMAIL=${SCHED_SA_EMAIL},OIDC_AUDIENCE=${URL}" \
  ${GREETING_TEMPLATE:+--set-env-vars="GREETING_TEMPLATE=${GREETING_TEMPLATE}"}

echo "→ scheduler может вызывать функцию (run.invoker)"
gcloud functions add-iam-policy-binding "$FUNCTION" --region="$REGION" --gen2 \
  --member="serviceAccount:${SCHED_SA_EMAIL}" --role="roles/run.invoker" >/dev/null

echo "→ cron 09:00 Europe/Moscow, 0 ретраев, OIDC на function SA"
gcloud scheduler jobs create http greeter-morning --location="$REGION" \
  --schedule="0 9 * * *" --time-zone="Europe/Moscow" \
  --uri="$URL" --http-method=POST --attempt-deadline=120s \
  --oidc-service-account-email="$SCHED_SA_EMAIL" \
  --retry-count=0 || \
  gcloud scheduler jobs update http greeter-morning --location="$REGION" \
    --schedule="0 9 * * *" --time-zone="Europe/Moscow" \
    --uri="$URL" --http-method=POST --attempt-deadline=120s \
    --oidc-service-account-email="$SCHED_SA_EMAIL" --retry-count=0

echo "Готово. Проверки: см. apps/greeter/README.md (curl-приёмки 5 и describe 6)."
