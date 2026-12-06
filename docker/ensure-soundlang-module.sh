#!/bin/sh
# Read-only gate: Sound Languages must already be present in the disposable lab.
set -eu
ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
FREEPBX_LAB_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
case "$FREEPBX_LAB_URL" in http://127.0.0.1:8080|http://localhost:8080|http://127.0.0.1:8081|http://localhost:8081) ;; *) echo 'Refusing a URL outside the fixed disposable FreePBX lab endpoint.' >&2; exit 2 ;; esac
modules=$(docker compose -f "$COMPOSE_FILE" exec -T pbx fwconsole ma list)
printf '%s\n' "$modules" | awk 'tolower($0) ~ /\| soundlang +\|/ && tolower($0) ~ /enabled/ { found=1 } END { exit !found }' || {
  echo 'The official Sound Languages module is not enabled in the disposable lab; enable it through FreePBX Module Admin and rerun.' >&2
  exit 1
}
echo 'Official Sound Languages module is enabled in the disposable lab.'
