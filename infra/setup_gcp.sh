#!/usr/bin/env bash
# One-time Google Cloud setup for PoochLo. Safe to re-run.
#   infra/setup_gcp.sh <project-id> [region] [budget]
# The budget is in the billing account's currency, e.g. 5500INR (about 60 USD).
# Needs: gcloud installed and `gcloud auth login` done by the project owner.
set -euo pipefail

PROJECT="${1:?usage: infra/setup_gcp.sh <project-id> [region]}"
REGION="${2:-asia-south1}"
BUDGET="${3:-5500INR}"
SA_NAME="poochlo-gateway"
SA="${SA_NAME}@${PROJECT}.iam.gserviceaccount.com"

echo "== Project ${PROJECT}, region ${REGION}"
gcloud config set project "${PROJECT}" >/dev/null
gcloud config set run/region "${REGION}" >/dev/null
gcloud config set compute/region "${REGION}" >/dev/null

echo "== Enabling APIs (takes a minute the first time)"
gcloud services enable \
  aiplatform.googleapis.com \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  bigquery.googleapis.com \
  secretmanager.googleapis.com \
  compute.googleapis.com \
  billingbudgets.googleapis.com

echo "== Service account for the gateway (least privilege)"
gcloud iam service-accounts describe "${SA}" >/dev/null 2>&1 ||
  gcloud iam service-accounts create "${SA_NAME}" --display-name="PoochLo live gateway"
for ROLE in roles/aiplatform.user roles/bigquery.dataEditor roles/bigquery.jobUser roles/secretmanager.secretAccessor; do
  gcloud projects add-iam-policy-binding "${PROJECT}" --member="serviceAccount:${SA}" --role="${ROLE}" --condition=None --quiet >/dev/null
done

echo "== Secrets (created empty; values are added when Atlas is up)"
for SECRET in atlas-user atlas-password gchat-webhook-url; do
  gcloud secrets describe "${SECRET}" >/dev/null 2>&1 ||
    gcloud secrets create "${SECRET}" --replication-policy=automatic >/dev/null
done

echo "== Budget alert at ${BUDGET}, counted before credits so it fires while credits still cover the cost"
BILLING="$(gcloud billing projects describe "${PROJECT}" --format='value(billingAccountName)' | sed 's#billingAccounts/##')"
if [[ -z "${BILLING}" ]]; then
  echo "!! No billing account is linked to this project. Link one, then re-run."
elif gcloud billing budgets list --billing-account="${BILLING}" --format='value(displayName)' 2>/dev/null | grep -qx "poochlo-budget"; then
  echo "   already exists"
else
  gcloud billing budgets create --billing-account="${BILLING}" --display-name="poochlo-budget" \
    --budget-amount="${BUDGET}" --filter-projects="projects/${PROJECT}" \
    --credit-types-treatment=exclude-all-credits \
    --threshold-rule=percent=0.5 --threshold-rule=percent=0.9 --threshold-rule=percent=1.0 >/dev/null ||
    echo "!! Could not create the budget (needs Billing Account Administrator). Create it in the console: ${BUDGET}, alerts at 50/90/100%, credits excluded."
fi

echo "== Done. Service account: ${SA}"
