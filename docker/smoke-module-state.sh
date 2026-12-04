#!/bin/sh
# Verify Module Admin state while preserving the fixture's exact prior state.
set -eu

ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
RUN_TAG="module-state-$(date +%s)-$$"
FIXTURE_SOURCE='/srv/pendingchanges/docker/fixtures/whatchangedlab'
FIXTURE_TARGET='/var/www/html/admin/modules/whatchangedlab'
INITIAL_PRESENT=0
INITIAL_ENABLED=''
INSTALLED_BY_TEST=0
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

module_row() {
  compose exec -T database mariadb -uasterisk -plocal-freepbx asterisk -N -e \
    "SELECT CONCAT(COUNT(*),':',COALESCE(MIN(enabled),''),':',COALESCE(MIN(version),'')) FROM modules WHERE modulename='whatchangedlab';" | tail -1
}
verify_files() {
  compose exec -T pbx sh -lc \
    "test -d '$FIXTURE_TARGET' && diff -qr '$FIXTURE_SOURCE' '$FIXTURE_TARGET' >/dev/null"
}
set_module_state() {
  action=$1
  compose exec -T pbx sh -lc \
    "su -s /bin/sh asterisk -c '/var/lib/asterisk/bin/fwconsole ma $action whatchangedlab'" >/dev/null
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

assert_discovery() {
  case_name=$1
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  printf '%s' "$report" | python3 -c '
import json,sys
r=json.load(sys.stdin); encoded=json.dumps(r,sort_keys=True)
assert "whatchangedlab" not in encoded and "WhatChanged Docker Module Fixture" not in encoded
actual={item.get("name") for item in r.get("changes",[]) if item.get("source")=="database"}
assert actual == {"modules"}, actual
assert r.get("apply_config_pending") is True
print("privacy-safe Module Admin discovery source=modules")
'
}
assert_live() { compose exec -T pbx php /srv/pendingchanges/docker/assert-module-status.php "$1"; }

restore_initial() {
  row=$(module_row)
  count=${row%%:*}
  rest=${row#*:}; enabled=${rest%%:*}
  if [ "$INITIAL_PRESENT" -eq 1 ]; then
    if [ "$count" != 1 ]; then
      echo 'Cannot restore fixture: its module registration disappeared.' >&2; return 1
    fi
    verify_files
    if [ "$enabled" != "$INITIAL_ENABLED" ]; then
      if [ "$INITIAL_ENABLED" = 1 ]; then set_module_state enable; else set_module_state disable; fi
      apply_clean
    fi
    return 0
  fi
  if [ "$count" = 1 ]; then
    verify_files
    compose exec -T pbx sh -lc \
      "su -s /bin/sh asterisk -c '/var/lib/asterisk/bin/fwconsole ma uninstall whatchangedlab'" >/dev/null
    compose exec -T pbx sh -lc \
      "if [ -e '$FIXTURE_TARGET' ]; then test \"\$(realpath '$FIXTURE_TARGET')\" = '$FIXTURE_TARGET' && diff -qr '$FIXTURE_SOURCE' '$FIXTURE_TARGET' >/dev/null && rm -rf '$FIXTURE_TARGET'; fi"
    apply_clean
  elif [ "$count" != 0 ]; then
    echo 'Cannot restore fixture: duplicate module registrations exist.' >&2; return 1
  fi
}

finish() {
  result=$?
  trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ] && [ "$NORMALIZE_ACTIVE" -eq 1 ] && [ -n "$NORMALIZE_ORIGINAL" ]; then
    if "$ROOT_DIR/docker/seed-advanced-breaker.sh" "$NORMALIZE_ORIGINAL" >/dev/null; then
      "$ROOT_DIR/docker/reload-freepbx-lab.sh" >/dev/null || true
    fi
  fi
  if [ "$result" -ne 0 ]; then restore_initial || true; fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

started_at=$(date +%s)
compose up -d --wait database pbx custom-watcher >/dev/null
attempts=0
while [ "$attempts" -lt 90 ]; do
  if compose exec -T custom-watcher python -c "import json;s=json.load(open('/var/lib/pendingchanges-watcher/status.json'));assert s.get('observed_at',0)>=$started_at" >/dev/null 2>&1; then
    break
  fi
  attempts=$((attempts + 1)); sleep 1
done
[ "$attempts" -lt 90 ] || { echo 'Watcher did not complete a current post-start observation.' >&2; exit 1; }
row=$(module_row)
count=${row%%:*}; rest=${row#*:}; enabled=${rest%%:*}; version=${rest#*:}
case "$count" in
  0)
    compose exec -T pbx sh -lc "test ! -e '$FIXTURE_TARGET'"
    compose exec -T pbx sh -lc "cp -R '$FIXTURE_SOURCE' '$FIXTURE_TARGET' && chown -R asterisk:asterisk '$FIXTURE_TARGET' && su -s /bin/sh asterisk -c '/var/lib/asterisk/bin/fwconsole ma install whatchangedlab'" >/dev/null
    INSTALLED_BY_TEST=1
    enabled=$(module_row); enabled=${enabled#*:}; enabled=${enabled%%:*}
    apply_clean
    ;;
  1)
    [ "$version" = '17.0.0.1' ] || { echo 'Refusing to use a same-named module with a different version.' >&2; exit 1; }
    verify_files
    INITIAL_PRESENT=1
    INITIAL_ENABLED=$enabled
    ;;
  *) echo 'Refusing to test duplicate whatchangedlab module registrations.' >&2; exit 1 ;;
esac

provenance=$(compose exec -T custom-watcher python -c \
  'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("baseline_provenance",{}).get("state","unknown"))')
if [ "$provenance" = uncertain ]; then
  compose exec -T custom-watcher python -c "import json;s=json.load(open('/var/lib/pendingchanges-watcher/status.json'));assert $clean_state" >/dev/null
  normalize_trusted_baseline
else
  wait_for "$clean_state"
fi

current=$(module_row); current=${current#*:}; current=${current%%:*}
if [ "$current" = 1 ]; then
  action=disable; before_state=1; after_state=0; page_stage=disable
else
  action=enable; before_state=0; after_state=1; page_stage=enable
fi

"$ROOT_DIR/docker/coverage-discovery" begin "$RUN_TAG-change" >/dev/null
set_module_state "$action"
wait_for "s.get('need_reload') and set(s.get('database_drift',{}))=={'modules'} and not s.get('astdb_drift') and not s.get('file_drift') and not s.get('voicemail_drift') and any(u.get('key')=='whatchangedlab' and u.get('identity',{}).get('__wc_name')=='WhatChanged Docker Module Fixture' and u.get('fields',{}).get('enabled')=={'before':$before_state,'after':$after_state} for u in s['database_drift']['modules'].get('updated',[]))"
assert_discovery "$RUN_TAG-change"
assert_live "$page_stage"
apply_clean

"$ROOT_DIR/docker/coverage-discovery" begin "$RUN_TAG-restore" >/dev/null
if [ "$before_state" = 1 ]; then set_module_state enable; restore_stage=enable; else set_module_state disable; restore_stage=disable; fi
wait_for "s.get('need_reload') and set(s.get('database_drift',{}))=={'modules'} and not s.get('astdb_drift') and not s.get('file_drift') and not s.get('voicemail_drift') and any(u.get('key')=='whatchangedlab' and u.get('fields',{}).get('enabled')=={'before':$after_state,'after':$before_state} for u in s['database_drift']['modules'].get('updated',[]))"
assert_discovery "$RUN_TAG-restore"
assert_live "$restore_stage"
apply_clean

restore_initial
trap - EXIT HUP INT TERM
echo 'state-preserving FreePBX Module Admin lifecycle passed'
