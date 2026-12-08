#!/usr/bin/env bash
# Деплой SPEC-001 в Google Cloud (приёмки 5–6). Запускать из Cloud Shell/Linux
# с включённым gcloud. Секретов в файле нет: токен берётся из env BOT_TOKEN
# и кладётся в переменные функции (виден в настройках функции — осознанный
# компромисс владельца для личного бота).
#
# Требуемые переменные: BOT_TOKEN, TELEGRAM_CHAT_ID
set -euo pipefail

PROJECT="${PROJECT:-myzendev}"
REGION="${REGION:-europe-west1}"
FUNCTION="${FUNCTION:-greeter}"
DATASET="birthday"
CHAT_ID="${TELEGRAM_CHAT_ID:?задайте TELEGRAM_CHAT_ID (id группы, напр. -100123...)}"
: "${BOT_TOKEN:?задайте BOT_TOKEN в окружении (не в файле/истории)}"

gcloud config set project "$PROJECT" >/dev/null

SCHED_SA="greeter-sched"
SCHED_SA_EMAIL="${SCHED_SA}@${PROJECT}.iam.gserviceaccount.com"

ENV_VARS="BQ_PROJECT=${PROJECT},BQ_DATASET=${DATASET},PEOPLE_TABLE=people_sheet,SENT_TABLE=sent_marks,FIO_COLUMN=string_field_1,BIRTH_COLUMN=string_field_7,TELEGRAM_CHAT_ID=${CHAT_ID},TELEGRAM_BOT_TOKEN=${BOT_TOKEN}"
[ -n "${GREETING_TEMPLATE:-}" ] && ENV_VARS="${ENV_VARS},GREETING_TEMPLATE=${GREETING_TEMPLATE}"

echo "→ сервисный аккаунт Scheduler'а"
gcloud iam service-accounts create "$SCHED_SA" --display-name "Birthday greeter scheduler" || true

echo "→ таблица sent_marks (если ещё нет)"
bq query --use_legacy_sql=false \
  "CREATE TABLE IF NOT EXISTS \`${PROJECT}.${DATASET}.sent_marks\` (chat_id STRING NOT NULL, person_key STRING NOT NULL, sent_date DATE NOT NULL, sent_at TIMESTAMP NOT NULL);"

echo "→ деплой функции (приватная: звонить может только держатель run.invoker)"
gcloud functions deploy "$FUNCTION" \
  --gen2 --runtime=python312 --region="$REGION" --entry-point=handle \
  --source=apps/greeter --trigger-http --no-allow-unauthenticated \
  --timeout=120s --memory=256MB --set-env-vars="$ENV_VARS"

URL="$(gcloud functions describe "$FUNCTION" --gen2 --region="$REGION" --format='value(serviceConfig.uri)')"
echo "→ функция: $URL"

echo "→ Scheduler'у можно вызывать функцию"
gcloud functions add-iam-policy-binding "$FUNCTION" --region="$REGION" --gen2 \
  --member="serviceAccount:${SCHED_SA_EMAIL}" --role="roles/run.invoker" >/dev/null

echo "→ cron 09:00 Europe/Moscow, 0 ретраев"
gcloud scheduler jobs create http greeter-morning --location="$REGION" \
  --schedule="0 9 * * *" --time-zone="Europe/Moscow" \
  --uri="$URL" --http-method=POST --attempt-deadline=120s \
  --oidc-service-account-email="$SCHED_SA_EMAIL" --retry-count=0 || \
gcloud scheduler jobs update http greeter-morning --location="$REGION" \
  --schedule="0 9 * * *" --time-zone="Europe/Moscow" \
  --uri="$URL" --http-method=POST --attempt-deadline=120s \
  --oidc-service-account-email="$SCHED_SA_EMAIL" --retry-count=0

echo "Готово. Приёмки: apps/greeter/README.md (scheduler run → сообщение → повтор → нет дубля)."
