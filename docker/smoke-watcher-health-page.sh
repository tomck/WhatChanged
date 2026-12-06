#!/bin/sh
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
WATCHER_VERSION=$(sed -n 's/^watcher_version=//p' "$ROOT_DIR/deploy/release-versions.sh")
MODULE_VERSION=$(sed -n 's/^module_version=//p' "$ROOT_DIR/deploy/release-versions.sh")
ENV_FILE=${FREEPBX_LAB_ENV_FILE:-"$ROOT_DIR/.env.lab"}
BASE_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}

case "$BASE_URL" in
  http://127.0.0.1:*|http://localhost:*) ;;
  *) echo 'Refusing to test watcher health outside the local Docker lab.' >&2; exit 2 ;;
esac
[ -r "$ENV_FILE" ] || { echo "Missing local lab credentials: $ENV_FILE" >&2; exit 2; }
set -a
# shellcheck source=/dev/null
. "$ENV_FILE"
set +a

COOKIE_JAR=$(mktemp)
PAGE_FILE=$(mktemp)
trap 'rm -f "$COOKIE_JAR" "$PAGE_FILE"' EXIT HUP INT TERM
curl -fsS -c "$COOKIE_JAR" "$BASE_URL/admin/config.php" >/dev/null
curl -fsS -L -b "$COOKIE_JAR" -c "$COOKIE_JAR" \
  --data-urlencode "username=$FREEPBX_LAB_ADMIN_USER" \
  --data-urlencode "password=$FREEPBX_LAB_ADMIN_PASSWORD" \
  -o /dev/null "$BASE_URL/admin/config.php"
curl -fsS -b "$COOKIE_JAR" -o "$PAGE_FILE" \
  "$BASE_URL/admin/config.php?display=pendingchanges"
grep -q 'Watcher health' "$PAGE_FILE"
grep -q 'Module version' "$PAGE_FILE"
grep -q "<span>$MODULE_VERSION</span>" "$PAGE_FILE"
grep -q 'Automatically check for new versions' "$PAGE_FILE"
if grep -q "<span>-$MODULE_VERSION</span>" "$PAGE_FILE"; then
  echo 'Module update panel rendered the shell fallback operator as part of the version.' >&2
  exit 1
fi
grep -q '>Healthy<' "$PAGE_FILE"
grep -q 'Current full watcher snapshot' "$PAGE_FILE"
grep -q 'Watcher payload' "$PAGE_FILE"
grep -q '>Current<' "$PAGE_FILE"
grep -q 'Continuity verified' "$PAGE_FILE"
grep -q 'Loaded for this FreePBX web request' "$PAGE_FILE"
grep -q 'Expand all evidence' "$PAGE_FILE"
grep -q 'Collapse all evidence' "$PAGE_FILE"
DOCTOR=$(docker compose -f "$ROOT_DIR/docker/docker-compose.yml" exec -T pbx \
  sh -lc 'su -s /bin/sh asterisk -c "php /var/www/html/admin/modules/pendingchanges/bin/pendingchanges doctor"')
echo "$DOCTOR" | grep -qx 'watcher_state=healthy'
echo "$DOCTOR" | grep -qx 'data_current=yes'
echo "$DOCTOR" | grep -qx 'baseline_provenance=trusted'
echo "$DOCTOR" | grep -qx 'coverage_regressed=no'
echo "$DOCTOR" | grep -qx 'coverage_regressed_tables='
echo "$DOCTOR" | grep -qx 'sensor_configured=yes'
echo "$DOCTOR" | grep -qx 'sensor_loaded=not_applicable_cli'
echo "$DOCTOR" | grep -qx 'sensor_runtime_check=FreePBX_Reports_Pending_Changes_Tripwire'
echo "$DOCTOR" | grep -qx 'watcher_payload_state=current'
echo "$DOCTOR" | grep -qx "embedded_watcher_version=$WATCHER_VERSION"
echo "$DOCTOR" | grep -qx "installed_watcher_version=$WATCHER_VERSION"
echo "$DOCTOR" | grep -qx 'watcher_payload_current=yes'
echo 'Authenticated FreePBX watcher-health page passed'
