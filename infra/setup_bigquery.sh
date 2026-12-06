#!/usr/bin/env bash
# Creates the BigQuery dataset and tables. Safe to re-run.
#   infra/setup_bigquery.sh <project-id> [dataset] [location]
set -euo pipefail
PROJECT="${1:?usage: infra/setup_bigquery.sh <project-id> [dataset] [location]}"
DATASET="${2:-poochlo}"
LOCATION="${3:-asia-south1}"
HERE="$(cd "$(dirname "$0")" && pwd)"

bq --project_id="${PROJECT}" show "${DATASET}" >/dev/null 2>&1 ||
  bq --project_id="${PROJECT}" --location="${LOCATION}" mk --dataset --description="PoochLo metrics: turns, tool calls, audit, work orders, trial, benchmark" "${DATASET}"
sed "s/\${DATASET}/${DATASET}/g" "${HERE}/bigquery_schema.sql" |
  bq --project_id="${PROJECT}" --location="${LOCATION}" query --use_legacy_sql=false --quiet >/dev/null
echo "dataset ${PROJECT}:${DATASET} (${LOCATION}):"
bq --project_id="${PROJECT}" ls "${DATASET}" | tail -n +3 | awk '{print "  " $1}'
