#!/bin/sh
# Validate a collision-safe disabled custom-trunk lifecycle in Docker.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
RUN_TAG="custom-trunk-$(date +%s)-$$"
OWNED_CREATED=0
NORMALIZE_ACTIVE=0
NORMALIZE_ORIGINAL=''
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"

compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
observed_at() {
  compose exec -T custom-watcher python -c \
    'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])'
}
wait_for() {
  expression=$1; attempts=0
  while [ "$attempts" -lt 90 ]; do
    if compose exec -T custom-watcher python -c "
import json,time
s=json.load(open('/var/lib/pendingchanges-watcher/status.json'))
assert time.time()-float(s.get('observed_at',0)) < 120
assert s.get('baseline_provenance',{}).get('state') == 'trusted'
assert ($expression)
" >/dev/null 2>&1; then return 0; fi
    attempts=$((attempts + 1)); sleep 1
  done
  compose exec -T custom-watcher python -c 'import json;print(json.dumps(json.load(open("/var/lib/pendingchanges-watcher/status.json")),indent=2))'
  return 1
}

clean_state="not s.get('need_reload') and not any(v.get(k) for v in s.get('database_drift',{}).values() for k in ('added','removed','updated')) and not s.get('astdb_drift') and not s.get('file_drift') and not s.get('voicemail_drift')"
apply_clean() {
  before=$(observed_at)
  "$ROOT_DIR/docker/reload-freepbx-lab.sh" >/dev/null
  wait_for "s.get('observed_at',0)>$before and $clean_state"
}

normalize_trusted_baseline() {
  original=$(compose exec -T database mariadb -uasterisk -plocal-freepbx asterisk -N -e \
    "SELECT value FROM freepbx_settings WHERE keyword='RINGTIMER';")
  NORMALIZE_ORIGINAL=$original; NORMALIZE_ACTIVE=1
  case "$original" in 15) staged=16 ;; *) staged=15 ;; esac
  before=$(observed_at)
  "$ROOT_DIR/docker/seed-advanced-breaker.sh" "$staged" >/dev/null
  attempts=0
  while [ "$attempts" -lt 90 ]; do
    if compose exec -T custom-watcher python -c "
import json,time
s=json.load(open('/var/lib/pendingchanges-watcher/status.json'))
updates=s.get('database_drift',{}).get('freepbx_settings',{}).get('updated',[])
ring=[item for item in updates if item.get('key')=='RINGTIMER']
assert time.time()-float(s.get('observed_at',0)) < 120 and s.get('observed_at',0)>$before
assert s.get('need_reload') and set(s.get('database_drift',{}))=={'freepbx_settings'}
assert len(ring)==1 and ring[0].get('fields',{}).get('value')=={'before':'$original','after':'$staged'}
assert not s.get('astdb_drift') and not s.get('file_drift') and not s.get('voicemail_drift')
" >/dev/null 2>&1; then break; fi
    attempts=$((attempts + 1)); sleep 1
  done
  [ "$attempts" -lt 90 ] || return 1
  apply_clean
  "$ROOT_DIR/docker/seed-advanced-breaker.sh" "$original" >/dev/null
  wait_for "s.get('need_reload') and set(s.get('database_drift',{}))=={'freepbx_settings'}"
  apply_clean
  NORMALIZE_ACTIVE=0
}

assert_report() {
  case_name=$1
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  printf '%s' "$report" | python3 -c '
import json,sys
r=json.load(sys.stdin); encoded=json.dumps(r,sort_keys=True)
for forbidden in ("WhatChanged Lab Custom Trunk", "WhatChanged_Lab_Custom_Trunk", "Local/invalid@from-internal", "$OUTNUM$"):
    assert forbidden not in encoded
actual={item.get("name") for item in r.get("changes",[]) if item.get("source")=="database"}
assert actual == {"trunks"}, actual
assert r.get("apply_config_pending") is True
print("privacy-safe custom-trunk discovery source=trunks")
'
}
assert_live() { compose exec -T pbx php /srv/pendingchanges/docker/assert-trunk-status.php "$1"; }

finish() {
  result=$?
  trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ] && [ "$NORMALIZE_ACTIVE" -eq 1 ] && [ -n "$NORMALIZE_ORIGINAL" ]; then
    if "$ROOT_DIR/docker/seed-advanced-breaker.sh" "$NORMALIZE_ORIGINAL" >/dev/null; then
      "$ROOT_DIR/docker/reload-freepbx-lab.sh" >/dev/null || true
    fi
  fi
  if [ "$result" -ne 0 ] && [ "$OWNED_CREATED" -eq 1 ]; then
    if FREEPBX_TRUNK_ACTION=cleanup "$ROOT_DIR/docker/seed-trunk.sh"; then
      if compose exec -T database mariadb -uasterisk -plocal-freepbx asterisk -N -e \
        "SELECT value FROM admin WHERE variable='need_reload'" | grep -qx true; then
        apply_clean || true
      fi
    else
      echo 'Owned trunk cleanup failed closed; inspect only the disposable Docker lab.' >&2
    fi
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

compose up -d --wait database pbx custom-watcher >/dev/null
provenance=$(compose exec -T custom-watcher python -c \
  'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("baseline_provenance",{}).get("state","unknown"))')
if [ "$provenance" = uncertain ]; then
  compose exec -T custom-watcher python -c "import json;s=json.load(open('/var/lib/pendingchanges-watcher/status.json'));assert $clean_state" >/dev/null
  normalize_trusted_baseline
else
  wait_for "$clean_state"
fi

"$ROOT_DIR/docker/coverage-discovery" begin "$RUN_TAG-create" >/dev/null
"$ROOT_DIR/docker/seed-trunk.sh"
OWNED_CREATED=1
wait_for "s.get('need_reload') and set(s.get('database_drift',{}))=={'trunks'} and not s.get('astdb_drift') and not s.get('file_drift') and not s.get('voicemail_drift') and len(s['database_drift']['trunks'].get('added',[]))==1 and s['database_drift']['trunks']['added'][0].get('name')=='WhatChanged_Lab_Custom_Trunk' and s['database_drift']['trunks']['added'][0].get('channelid')=='[redacted]' and s['database_drift']['trunks']['added'][0].get('disabled')=='on'"
assert_report "$RUN_TAG-create"
assert_live create
apply_clean

"$ROOT_DIR/docker/coverage-discovery" begin "$RUN_TAG-update" >/dev/null
FREEPBX_TRUNK_ACTION=update "$ROOT_DIR/docker/seed-trunk.sh"
wait_for "s.get('need_reload') and set(s.get('database_drift',{}))=={'trunks'} and not s.get('astdb_drift') and not s.get('file_drift') and not s.get('voicemail_drift') and any(u.get('fields',{}).get('name')=={'before':'WhatChanged_Lab_Custom_Trunk','after':'WhatChanged_Lab_Custom_Trunk_Updated'} for u in s['database_drift']['trunks'].get('updated',[]))"
assert_report "$RUN_TAG-update"
assert_live update
apply_clean

"$ROOT_DIR/docker/coverage-discovery" begin "$RUN_TAG-remove" >/dev/null
FREEPBX_TRUNK_ACTION=cleanup "$ROOT_DIR/docker/seed-trunk.sh"
wait_for "s.get('need_reload') and set(s.get('database_drift',{}))=={'trunks'} and not s.get('astdb_drift') and not s.get('file_drift') and not s.get('voicemail_drift') and len(s['database_drift']['trunks'].get('removed',[]))==1 and s['database_drift']['trunks']['removed'][0].get('channelid')=='[redacted]'"
assert_report "$RUN_TAG-remove"
assert_live remove
apply_clean
OWNED_CREATED=0

trap - EXIT HUP INT TERM
echo 'collision-safe authenticated disabled custom-trunk lifecycle passed'
