#!/usr/bin/env bash
# Startup script for the Atlas CMMS VM (Ubuntu). Runs as root on every boot and is safe to re-run.
# It installs Docker, checks out Atlas at a pinned commit, generates its secrets once, and puts
# Caddy in front for HTTPS on a cmms.<ip-with-dashes>.sslip.io hostname (no domain needed).
set -euo pipefail

ATLAS_REPO="https://github.com/Grashjs/cmms"
ATLAS_REF="e9a44ac7ba6f5aecc92583b0427a6d194c93488b"   # main as of 6 Dec 2026
DIR=/opt/atlas
META="http://metadata.google.internal/computeMetadata/v1/instance"
meta() { curl -sf -H 'Metadata-Flavor: Google' "${META}/$1"; }

# An e2-medium has 4 GB for a JVM, Postgres, MinIO and two web servers: add swap.
if [[ ! -f /swapfile ]]; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
swapon -a || true

if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sh
fi

if [[ ! -d "${DIR}/.git" ]]; then
  git clone "${ATLAS_REPO}" "${DIR}"
  git -C "${DIR}" checkout --quiet "${ATLAS_REF}"
fi
cd "${DIR}"

IP="$(meta network-interfaces/0/access-configs/0/external-ip)"
HOST="cmms.${IP//./-}.sslip.io"
ADMIN_EMAIL="$(meta attributes/atlas-admin-email || true)"

# Secrets are generated on the VM, once, and never leave it. The shared JWT key that ships in
# Atlas's .env.example must not be used: tokens signed with it can be forged.
if [[ ! -f .env ]]; then
  umask 077
  cat > .env <<ENV
POSTGRES_USER=atlas
POSTGRES_PWD=$(openssl rand -hex 24)
MINIO_USER=atlas
MINIO_PASSWORD=$(openssl rand -hex 24)
JWT_SECRET_KEY=$(openssl rand -base64 32)
STORAGE_TYPE=MINIO
INVITATION_VIA_EMAIL=false
ENABLE_EMAIL_NOTIFICATIONS=false
ENV
fi
# These two follow the VM's address and the configured admin, so they are rewritten on each boot.
sed -i '/^PUBLIC_SERVER_URL=/d;/^ALLOWED_ORGANIZATION_ADMINS=/d' .env
{
  echo "PUBLIC_SERVER_URL=https://${HOST}"
  # Only this address may create an organisation; Atlas's signup endpoint is otherwise open to anyone.
  echo "ALLOWED_ORGANIZATION_ADMINS=${ADMIN_EMAIL}"
} >> .env

cat > docker-compose.override.yml <<'YML'
services:
  caddy:
    image: caddy:2-alpine
    container_name: atlas_caddy
    restart: unless-stopped
    depends_on: [nginx]
    ports: ["80:80", "443:443"]
    environment:
      ATLAS_HOST: ${ATLAS_HOST}
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile:ro
      - caddy_data:/data
  postgres: { restart: unless-stopped }
  api:
    restart: unless-stopped
    environment:
      # Atlas limits each signed-in user to 100 requests a minute and 1,000 an hour by default.
      # The gateway signs in as one account for every technician, and the benchmark and trial
      # make many calls, so this instance allows more.
      RATE_LIMIT_AUTHENTICATED_SHORT: "600"
      RATE_LIMIT_AUTHENTICATED_LONG: "20000"
  frontend: { restart: unless-stopped }
  minio: { restart: unless-stopped }
  nginx: { restart: unless-stopped }
volumes:
  caddy_data:
YML

cat > Caddyfile <<'CADDY'
{$ATLAS_HOST} {
	encode gzip
	reverse_proxy nginx:80
}
CADDY

ATLAS_HOST="${HOST}" docker compose up -d
echo "Atlas CMMS starting at https://${HOST}"
