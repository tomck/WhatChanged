#!/bin/sh
# Run the complete disposable-lab release gate.  Every child script refuses a
# non-local URL and cleans up only its own fixture records.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
MODULE_VERSION=$(sed -n 's:.*<version>\([^<]*\)</version>.*:\1:p' "$ROOT_DIR/module.xml" | head -n 1)
WATCHER_VERSION=$(sed -n 's/^Version: //p' "$ROOT_DIR/packaging/watcher/DEBIAN/control")
FREEPBX_LAB_PORT=${FREEPBX_LAB_PORT:-8080}
FREEPBX_LAB_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:$FREEPBX_LAB_PORT}
FREEPBX_WEB_SERVER=${FREEPBX_WEB_SERVER:-apache}
export FREEPBX_LAB_PORT FREEPBX_LAB_URL FREEPBX_WEB_SERVER
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"

"$ROOT_DIR/docker/test-reload-freepbx-lab.sh"
python3 "$ROOT_DIR/docker/custom-watcher/test_coverage_discovery.py"
python3 "$ROOT_DIR/docker/test-voicemail-fixture.py"
php "$ROOT_DIR/docker/test-breaker-presentation.php"
php "$ROOT_DIR/docker/test-outbound-route-presentation.php"
php "$ROOT_DIR/docker/test-trunk-presentation.php"
php "$ROOT_DIR/docker/test-module-presentation.php"
php "$ROOT_DIR/docker/test-recording-presentation.php"
python3 "$ROOT_DIR/docker/test-system-recording-fixture.py"
php "$ROOT_DIR/docker/test-system-recording-presentation.php"
python3 "$ROOT_DIR/docker/test-inbound-route-fixture.py"
php "$ROOT_DIR/docker/test-inbound-route-presentation.php"
python3 "$ROOT_DIR/docker/test-queue-form-fixture.py"
php "$ROOT_DIR/docker/test-queue-presentation.php"
python3 "$ROOT_DIR/docker/test-ringgroup-form-fixture.py"
php "$ROOT_DIR/docker/test-ringgroup-presentation.php"
python3 "$ROOT_DIR/docker/test-time-group-condition-fixture.py"
php "$ROOT_DIR/docker/test-time-group-condition-presentation.php"
python3 "$ROOT_DIR/docker/test-ivr-form-fixture.py"
php "$ROOT_DIR/docker/test-ivr-presentation.php"
python3 "$ROOT_DIR/docker/test-followme-form-fixture.py"
php "$ROOT_DIR/docker/test-followme-presentation.php"
python3 "$ROOT_DIR/docker/test-misc-form-fixture.py"
php "$ROOT_DIR/docker/test-misc-presentation.php"
python3 "$ROOT_DIR/docker/test-userman-form-fixture.py"

# Profile-only services are not rebuilt by `up --build` unless their profile
# is active. Build the smoke driver explicitly so the gate always tests the
# checked-out assertions instead of a stale local image.
docker compose -f "$COMPOSE_FILE" build pbx custom-watcher smoke
# Recreate the serving containers so a prior nginx or Apache run cannot retain
# the wrong environment. Named volumes remain intact across this ordinary
# recreation; only the disposable processes are replaced.
docker compose -f "$COMPOSE_FILE" up -d --force-recreate pbx custom-watcher
docker compose -f "$COMPOSE_FILE" up -d
"$ROOT_DIR/docker/bootstrap-freepbx.sh"
if [ "$FREEPBX_WEB_SERVER" = apache ]; then
  docker compose -f "$COMPOSE_FILE" exec -T pbx sh -eu -c '
    pgrep -x apache2 >/dev/null
    ! pgrep -x nginx >/dev/null
    ! pgrep -x php-fpm8.2 >/dev/null
  '
fi
"$ROOT_DIR/scripts/package-module.sh" --target 17 --output-dir "$ROOT_DIR/dist" >/dev/null
"$ROOT_DIR/scripts/package-watcher.sh" >/dev/null
"$ROOT_DIR/docker/validate-module-archive.sh" "$ROOT_DIR/dist/pendingchanges-$MODULE_VERSION.tgz"
"$ROOT_DIR/docker/smoke-embedded-watcher.sh"
"$ROOT_DIR/docker/validate-watcher-package.sh" "$ROOT_DIR/dist/what-changed-watcher_${WATCHER_VERSION}_all.deb"
docker compose -f "$COMPOSE_FILE" exec -T custom-watcher python /usr/local/bin/test_watcher.py
"$ROOT_DIR/docker/smoke-limited-database-account.sh"
docker compose -f "$COMPOSE_FILE" exec -T pbx sh -lc \
  'php /srv/pendingchanges/docker/test-request-audit.php /tmp/what-changed-request-audit-test.jsonl && rm -f /tmp/what-changed-request-audit-test.jsonl'
docker compose -f "$COMPOSE_FILE" exec -T pbx php \
  /srv/pendingchanges/docker/test-framework-fallback.php \
  /var/www/html/admin/modules/pendingchanges
docker compose -f "$COMPOSE_FILE" exec -T pbx php /srv/pendingchanges/docker/test-baseline-migration.php
docker compose -f "$COMPOSE_FILE" run --rm smoke
python3 "$ROOT_DIR/docker/test-fixture-dispatch-style.py"
"$ROOT_DIR/docker/smoke-freepbx-http.sh"
"$ROOT_DIR/docker/smoke-breakers.sh"
"$ROOT_DIR/docker/smoke-astdb.sh"
"$ROOT_DIR/docker/smoke-extension-recording.sh"
"$ROOT_DIR/docker/smoke-core-recording.sh"
"$ROOT_DIR/docker/smoke-voicemail-email.sh"
"$ROOT_DIR/docker/smoke-astdb-secret-baseline.sh"
"$ROOT_DIR/docker/smoke-module-state.sh"
"$ROOT_DIR/docker/smoke-userman-setting.sh"
"$ROOT_DIR/docker/smoke-system-recording.sh"
"$ROOT_DIR/docker/smoke-fax-settings.sh"
"$ROOT_DIR/docker/smoke-endpoint-manager.sh"
"$ROOT_DIR/docker/smoke-outbound-route.sh"
"$ROOT_DIR/docker/smoke-inbound-routes.sh"
"$ROOT_DIR/docker/smoke-queues.sh"
"$ROOT_DIR/docker/smoke-ringgroups.sh"
"$ROOT_DIR/docker/ensure-timeconditions-module.sh"
"$ROOT_DIR/docker/smoke-time-group-condition.sh"
"$ROOT_DIR/docker/smoke-ivr.sh"
"$ROOT_DIR/docker/smoke-followme.sh"
"$ROOT_DIR/docker/ensure-misc-modules.sh"
"$ROOT_DIR/docker/smoke-misc-applications.sh"
python3 "$ROOT_DIR/docker/test-conference-form-fixture.py"
php "$ROOT_DIR/docker/test-conference-presentation.php"
"$ROOT_DIR/docker/smoke-conferences.sh"
python3 "$ROOT_DIR/docker/test-callback-form-fixture.py"
php "$ROOT_DIR/docker/test-callback-presentation.php"
"$ROOT_DIR/docker/ensure-callback-module.sh"
"$ROOT_DIR/docker/smoke-callbacks.sh"
python3 "$ROOT_DIR/docker/test-announcement-form-fixture.py"
php "$ROOT_DIR/docker/test-announcement-presentation.php"
python3 "$ROOT_DIR/docker/test-paging-form-fixture.py"
php "$ROOT_DIR/docker/test-paging-presentation.php"
"$ROOT_DIR/docker/ensure-announcement-module.sh"
"$ROOT_DIR/docker/smoke-announcements.sh"
"$ROOT_DIR/docker/ensure-paging-module.sh"
"$ROOT_DIR/docker/smoke-paging.sh"
python3 "$ROOT_DIR/docker/test-pinsets-form-fixture.py"
php "$ROOT_DIR/docker/test-pinsets-presentation.php"
"$ROOT_DIR/docker/ensure-pinsets-module.sh"
"$ROOT_DIR/docker/smoke-pinsets.sh"
python3 "$ROOT_DIR/docker/test-soundlang-form-fixture.py"
php "$ROOT_DIR/docker/test-soundlang-presentation.php"
"$ROOT_DIR/docker/ensure-soundlang-module.sh"
"$ROOT_DIR/docker/smoke-soundlang.sh"
python3 "$ROOT_DIR/docker/test-customdest-form-fixture.py"
php "$ROOT_DIR/docker/test-customdest-presentation.php"
"$ROOT_DIR/docker/ensure-customappsreg-module.sh"
"$ROOT_DIR/docker/smoke-custom-destinations.sh"
python3 "$ROOT_DIR/docker/test-calendar-form-fixture.py"
php "$ROOT_DIR/docker/test-calendar-presentation.php"
"$ROOT_DIR/docker/ensure-calendar-module.sh"
"$ROOT_DIR/docker/smoke-calendar.sh"
"$ROOT_DIR/docker/smoke-trunk.sh"
"$ROOT_DIR/docker/smoke-watcher-health-page.sh"
"$ROOT_DIR/docker/smoke-redaction.sh"
"$ROOT_DIR/docker/smoke-watcher-recovery.sh"
"$ROOT_DIR/docker/smoke-watcher-uninstall.sh"
"$ROOT_DIR/docker/smoke-watcher-health-page.sh"

docker compose -f "$COMPOSE_FILE" exec -T custom-watcher python -c '
import json
status = json.load(open("/var/lib/pendingchanges-watcher/status.json"))
assert not status["need_reload"] and not status["database_drift"] and not status["astdb_drift"] and not status["file_drift"]
assert status.get("baseline_provenance", {}).get("state") == "trusted"
print("WhatChanged Docker release gate passed")
'
