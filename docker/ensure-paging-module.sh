#!/bin/sh
# Ensure the official GPL Paging module exists only in the disposable lab.
set -eu
ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
FREEPBX_LAB_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
case "$FREEPBX_LAB_URL" in http://127.0.0.1:8080|http://localhost:8080|http://127.0.0.1:8081|http://localhost:8081) ;; *) echo 'Refusing a URL outside the fixed disposable FreePBX lab endpoint.' >&2; exit 2 ;; esac
modules=$(docker compose -f "$COMPOSE_FILE" exec -T pbx fwconsole ma list)
if printf '%s\n' "$modules" | awk 'tolower($0) ~ /\| paging +\|/ && tolower($0) ~ /enabled/ { found=1 } END { exit !found }'; then
  echo 'Official Paging module is already enabled in the disposable lab.'
  exit 0
fi
docker compose -f "$COMPOSE_FILE" exec -T pbx fwconsole ma downloadinstall paging >/dev/null
modules=$(docker compose -f "$COMPOSE_FILE" exec -T pbx fwconsole ma list)
printf '%s\n' "$modules" | awk 'tolower($0) ~ /\| paging +\|/ && tolower($0) ~ /enabled/ { found=1 } END { exit !found }' || {
  echo 'FreePBX Module Admin did not enable the Paging module in the disposable lab.' >&2
  exit 1
}
echo 'Official Paging module was installed through FreePBX Module Admin.'
