#!/usr/bin/env bash
# Builds the app and gateway into one container (Cloud Build) and deploys it to Cloud Run.
# Safe to re-run: each run makes a new revision of the same service.
#   infra/deploy_gateway.sh           build and deploy
#   infra/deploy_gateway.sh --link    print the link to share (it carries the access code)
# Needs: infra/setup_gcp.sh done, Atlas up, and .env filled in (non-secret settings are read from it).
# To change the access code: add a new version to the secret `access-code`, then deploy again.
set -euo pipefail
cd "$(dirname "$0")/.."

SERVICE="poochlo"
PROJECT="$(gcloud config get-value project 2>/dev/null)"
REGION="$(gcloud config get-value run/region 2>/dev/null)"
REGION="${REGION:-asia-south1}"
SA="poochlo-gateway@${PROJECT}.iam.gserviceaccount.com"

link() {
  local url code
  url="$(gcloud run services describe "${SERVICE}" --region="${REGION}" --format='value(status.url)')"
  code="$(gcloud secrets versions access latest --secret=access-code)"
  echo "${url}/?code=${code}"
}
if [[ "${1:-}" == "--link" ]]; then link; exit 0; fi

# One value from .env, without a trailing "# comment" or surrounding spaces and quotes.
setting() { grep -E "^$1=" .env | tail -1 | cut -d= -f2- | sed -E 's/[[:space:]]+#.*$//; s/^[[:space:]]+//; s/[[:space:]]+$//; s/^"(.*)"$/\1/'; }
for KEY in GOOGLE_CLOUD_LOCATION LIVE_MODEL FLASH_MODEL FLASH_LOCATION ATLAS_BASE_URL BQ_DATASET; do
  [[ -n "$(setting "${KEY}")" ]] || { echo "!! ${KEY} is missing from .env"; exit 1; }
done
[[ -f backend/.cache/rag_embeddings.json ]] || { echo "!! backend/.cache is missing: start the gateway once locally so the documents are embedded."; exit 1; }

echo "== Access code (kept in Secret Manager; anyone with the shared link can use the app)"
gcloud secrets describe access-code >/dev/null 2>&1 || gcloud secrets create access-code --replication-policy=automatic >/dev/null
if [[ -z "$(gcloud secrets versions list access-code --filter='state=ENABLED' --format='value(name)' --limit=1)" ]]; then
  openssl rand -hex 6 | tr -d '\n' | gcloud secrets versions add access-code --data-file=- >/dev/null
  echo "   created"
fi

echo "== Deploying ${SERVICE} to ${REGION} in ${PROJECT} (the build takes a few minutes)"
# One instance, always on: session state (pending actions, lockout confirmations) lives in the gateway's memory,
# and a cold start in front of a technician would cost several seconds. Sockets may stay open for an hour.
gcloud run deploy "${SERVICE}" --source . --region="${REGION}" --quiet \
  --service-account="${SA}" --allow-unauthenticated \
  --min-instances=1 --max-instances=1 --concurrency=20 --timeout=3600 --session-affinity \
  --cpu=1 --memory=1Gi --cpu-boost \
  --set-env-vars="ENV=demo,GOOGLE_GENAI_USE_VERTEXAI=true,GOOGLE_CLOUD_PROJECT=${PROJECT},GOOGLE_CLOUD_LOCATION=$(setting GOOGLE_CLOUD_LOCATION),LIVE_MODEL=$(setting LIVE_MODEL),FLASH_MODEL=$(setting FLASH_MODEL),FLASH_LOCATION=$(setting FLASH_LOCATION),VAD_MODE=B,SERVER_VAD_SILENCE_MS=500,RAG_BACKEND=local,CMMS_BACKEND=atlas,ATLAS_BASE_URL=$(setting ATLAS_BASE_URL),BQ_DATASET=$(setting BQ_DATASET)" \
  --set-secrets="ATLAS_USER=atlas-user:latest,ATLAS_PASSWORD=atlas-password:latest,ACCESS_CODE=access-code:latest"

echo "== Deployed. Link to share:"
link
