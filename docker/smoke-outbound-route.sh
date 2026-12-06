#!/bin/sh
# Validate a collision-safe outbound-route lifecycle entirely in Docker.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
RUN_TAG="outbound-route-$(date +%s)-$$"
OWNED_CREATED=0
NORMALIZE_ACTIVE=0
NORMALIZE_ORIGINAL=''
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"

compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
observed_at() {
  compose exec -T custom-watcher python -c \
    'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])'
}

watcher_assert() {
  expression=$1
  attempts=0
  while [ "$attempts" -lt 90 ]; do
    if compose exec -T custom-watcher python -c "
import json,time
s=json.load(open('/var/lib/pendingchanges-watcher/status.json'))
assert time.time()-float(s.get('observed_at',0)) < 120
assert s.get('baseline_provenance',{}).get('state') == 'trusted'
assert ($expression)
" >/dev/null 2>&1; then return 0; fi
    attempts=$((attempts + 1))
    sleep 1
  done
  compose exec -T custom-watcher python -c '
import json
s=json.load(open("/var/lib/pendingchanges-watcher/status.json"))
print(json.dumps({"need_reload":s.get("need_reload"),"baseline_provenance":s.get("baseline_provenance"),"database_drift":s.get("database_drift"),"astdb_drift":s.get("astdb_drift"),"file_drift":s.get("file_drift"),"voicemail_drift":s.get("voicemail_drift")},indent=2))
'
  return 1
}

clean_state="not s.get('need_reload') and not any(v.get(k) for v in s.get('database_drift',{}).values() for k in ('added','removed','updated')) and not s.get('astdb_drift') and not s.get('file_drift') and not s.get('voicemail_drift')"

apply_and_wait_clean() {
  before=$(observed_at)
  "$ROOT_DIR/docker/reload-freepbx-lab.sh" >/dev/null
  watcher_assert "s.get('observed_at',0)>$before and $clean_state"
}

normalize_trusted_baseline() {
  original=$(compose exec -T database mariadb -uasterisk -plocal-freepbx asterisk -N -e \
    "SELECT value FROM freepbx_settings WHERE keyword='RINGTIMER';")
  NORMALIZE_ORIGINAL=$original
  NORMALIZE_ACTIVE=1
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
  [ "$attempts" -lt 90 ] || { echo 'Could not stage the reversible provenance-normalization fixture.' >&2; return 1; }
  apply_and_wait_clean
  "$ROOT_DIR/docker/seed-advanced-breaker.sh" "$original" >/dev/null
  watcher_assert "s.get('need_reload') and set(s.get('database_drift',{}))=={'freepbx_settings'}"
  apply_and_wait_clean
  NORMALIZE_ACTIVE=0
}

begin_case() { "$ROOT_DIR/docker/coverage-discovery" begin "$1" >/dev/null; }
assert_report() {
  case_name=$1
  expected_tables=$2
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  printf '%s' "$report" | EXPECTED_TABLES="$expected_tables" python3 -c '
import json,os,sys
r=json.load(sys.stdin)
encoded=json.dumps(r,sort_keys=True)
for forbidden in ("WhatChanged Lab Outbound Route", "WhatChanged Lab Outbound Route Updated", "9X.", "X."):
    assert forbidden not in encoded
actual={item.get("name") for item in r.get("changes",[]) if item.get("source")=="database"}
expected=set(os.environ["EXPECTED_TABLES"].split(","))
assert actual == expected, (actual,expected)
assert r.get("apply_config_pending") is True
print("privacy-safe outbound-route discovery sources="+",".join(sorted(actual)))
'
}

assert_live() {
  compose exec -T pbx php /srv/pendingchanges/docker/assert-outbound-route-status.php "$1"
}

cleanup_after_failure() {
  result=$?
  trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ] && [ "$NORMALIZE_ACTIVE" -eq 1 ] && [ -n "$NORMALIZE_ORIGINAL" ]; then
    if "$ROOT_DIR/docker/seed-advanced-breaker.sh" "$NORMALIZE_ORIGINAL" >/dev/null; then
      "$ROOT_DIR/docker/reload-freepbx-lab.sh" >/dev/null || true
    fi
  fi
  if [ "$result" -ne 0 ] && [ "$OWNED_CREATED" -eq 1 ]; then
    if FREEPBX_ROUTE_ACTION=cleanup "$ROOT_DIR/docker/seed-outbound-route.sh"; then
      if compose exec -T database mariadb -uasterisk -plocal-freepbx asterisk -N -e \
        "SELECT value FROM admin WHERE variable='need_reload'" | grep -qx true; then
        apply_and_wait_clean || true
      fi
    else
      echo 'Owned outbound-route cleanup failed closed; inspect only the disposable Docker lab.' >&2
    fi
  fi
  exit "$result"
}
trap cleanup_after_failure EXIT HUP INT TERM

compose up -d --wait database pbx custom-watcher >/dev/null
provenance=$(compose exec -T custom-watcher python -c \
  'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("baseline_provenance",{}).get("state","unknown"))')
if [ "$provenance" = uncertain ]; then
  compose exec -T custom-watcher python -c "
import json
s=json.load(open('/var/lib/pendingchanges-watcher/status.json'))
assert $clean_state
" >/dev/null
  normalize_trusted_baseline
else
  watcher_assert "$clean_state"
fi

begin_case "$RUN_TAG-create"
"$ROOT_DIR/docker/seed-outbound-route.sh"
OWNED_CREATED=1
watcher_assert "s.get('need_reload') and set(s.get('database_drift',{})) == {'outbound_routes','outbound_route_email','outbound_route_patterns','outbound_route_sequence'} and not s.get('astdb_drift') and not s.get('file_drift') and not s.get('voicemail_drift') and any(r.get('name') == 'WhatChanged Lab Outbound Route' for r in s['database_drift']['outbound_routes'].get('added',[])) and any(r.get('match_pattern_pass') == 'X.' for r in s['database_drift']['outbound_route_patterns'].get('added',[])) and len(s['database_drift']['outbound_route_email'].get('added',[])) == 1"
assert_report "$RUN_TAG-create" 'outbound_routes,outbound_route_email,outbound_route_patterns,outbound_route_sequence'
assert_live create
apply_and_wait_clean

begin_case "$RUN_TAG-update"
FREEPBX_ROUTE_ACTION=update "$ROOT_DIR/docker/seed-outbound-route.sh"
watcher_assert "s.get('need_reload') and set(s.get('database_drift',{})) == {'outbound_routes','outbound_route_patterns'} and not s.get('astdb_drift') and not s.get('file_drift') and not s.get('voicemail_drift') and any(u.get('fields',{}).get('name') == {'before':'WhatChanged Lab Outbound Route','after':'WhatChanged Lab Outbound Route Updated'} for u in s['database_drift']['outbound_routes'].get('updated',[])) and any(r.get('match_pattern_pass') == 'X.' for r in s['database_drift']['outbound_route_patterns'].get('removed',[])) and any(r.get('match_pattern_pass') == '9X.' for r in s['database_drift']['outbound_route_patterns'].get('added',[]))"
assert_report "$RUN_TAG-update" 'outbound_routes,outbound_route_patterns'
assert_live update
apply_and_wait_clean

begin_case "$RUN_TAG-remove"
FREEPBX_ROUTE_ACTION=cleanup "$ROOT_DIR/docker/seed-outbound-route.sh"
watcher_assert "s.get('need_reload') and set(s.get('database_drift',{})) == {'outbound_routes','outbound_route_email','outbound_route_patterns','outbound_route_sequence'} and not s.get('astdb_drift') and not s.get('file_drift') and not s.get('voicemail_drift') and bool(s['database_drift']['outbound_routes'].get('removed')) and bool(s['database_drift']['outbound_route_email'].get('removed')) and bool(s['database_drift']['outbound_route_patterns'].get('removed')) and bool(s['database_drift']['outbound_route_sequence'].get('removed'))"
assert_report "$RUN_TAG-remove" 'outbound_routes,outbound_route_email,outbound_route_patterns,outbound_route_sequence'
assert_live remove
apply_and_wait_clean
OWNED_CREATED=0

trap - EXIT HUP INT TERM
echo 'collision-safe authenticated outbound-route lifecycle passed'
