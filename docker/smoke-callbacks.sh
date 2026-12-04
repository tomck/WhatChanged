#!/bin/sh
# Authenticated Callbacks lifecycle in the fixed disposable FreePBX Docker lab.
set -eu
ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
BASE_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
RUN_TAG="callback-$(date +%s)"
EXTENSION=79073
EXTENSION_NAME='WhatChanged Callback Destination'
CALLBACK_NAME='WhatChanged synthetic callback'
CALLBACK_UPDATED="$CALLBACK_NAME Updated"
CALLBACK_DESTINATION="from-did-direct,$EXTENSION,1"
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"
case "$BASE_URL" in http://127.0.0.1:8080|http://localhost:8080|http://127.0.0.1:8081|http://localhost:8081) ;; *) echo 'Refusing a URL outside the fixed disposable FreePBX lab endpoint.' >&2; exit 2 ;; esac
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
fixture() { FREEPBX_LAB_URL="$BASE_URL" python3 "$ROOT_DIR/docker/callback-form-fixture.py" "$@"; }
observed_at() { compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])'; }
clean_state='not s["need_reload"] and not any(v.get("added") or v.get("removed") or v.get("updated") for v in s.get("database_drift",{}).values()) and not any((s.get("astdb_drift") or {}).get(k) for k in ("added","removed","updated")) and not s.get("file_drift") and not s.get("voicemail_drift") and s.get("baseline_provenance",{}).get("state")=="trusted"'
wait_for() {
  expression=$1; attempts=0
  while [ "$attempts" -lt 180 ]; do
    if compose exec -T custom-watcher python -c "import json,time;s=json.load(open('/var/lib/pendingchanges-watcher/status.json'));assert $expression" >/dev/null 2>&1; then return 0; fi
    attempts=$((attempts + 1)); sleep 1
  done
  echo 'Timed out waiting for exact Callback watcher evidence; state remains unknown.' >&2
  return 1
}
wait_newer() { wait_for "s.get('observed_at',0)>$1 and time.time()-s.get('observed_at',0)<120"; }
wait_clean() { wait_for "$clean_state and time.time()-s.get('observed_at',0)<120"; }
apply_clean() {
  before=$(observed_at)
  "$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
  wait_for "s.get('observed_at',0)>$before and $clean_state and time.time()-s.get('observed_at',0)<120"
}
needs_refresh() {
  compose exec -T custom-watcher python -c 'import json;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));d=s.get("database_drift",{});print(int(s.get("need_reload") or any(any(p.get(k) for k in ("added","removed","updated")) for p in d.values()) or any((s.get("astdb_drift") or {}).get(k) for k in ("added","removed","updated")) or s.get("file_drift") or s.get("voicemail_drift")))'
}
wait_exact_observation() {
  expected=$1; expected_families=$2; required=${3:-0}
  first_observation=$(observed_at); attempts=0
  while [ "$attempts" -lt 180 ]; do
    actual_families=$(compose exec -T custom-watcher python - "$first_observation" "$expected" "$expected_families" "$required" <<'PY' 2>/dev/null
import json,sys,time
minimum=float(sys.argv[1]); expected=set(filter(None,sys.argv[2].split(',')))
expected_families=set(filter(None,sys.argv[3].split(','))); required=sys.argv[4]=='1'
s=json.load(open('/var/lib/pendingchanges-watcher/status.json'))
assert s.get('observed_at',0)>minimum and time.time()-s.get('observed_at',0)<120
d=s.get('database_drift',{})
active={name for name,parts in d.items() if any(parts.get(k) for k in ('added','removed','updated'))}
assert active==expected,(active,expected)
ast=s.get('astdb_drift') or {}
families={str(row.get('key','')).split('/')[1] for op in ('added','removed','updated') for row in ast.get(op,[])}
assert families==expected_families,(families,expected_families)
assert not s.get('file_drift') and not s.get('voicemail_drift')
assert s.get('need_reload') is True
assert s.get('baseline_provenance',{}).get('state')=='trusted'
assert not required or any(any(s['database_drift'][t].get(op) for op in ('added','removed','updated')) for t in expected)
print(','.join(sorted(families)))
PY
    ) && {
      echo "watcher sources=$expected AstDB=${actual_families:-none}" >&2
      printf '%s' "$actual_families"
      return 0
    }
    attempts=$((attempts + 1)); sleep 1
  done
  echo 'Timed out waiting for a later stable watcher observation matching bounded Callback evidence.' >&2
  return 1
}
assert_report() {
  case_name=$1; sources=$2; columns=$3; astdb=$4; forbidden=$5
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  printf '%s' "$report" | FORBIDDEN="$forbidden" SOURCES="$sources" COLUMNS="$columns" ASTDB="$astdb" python3 -c '
import json,os,sys
r=json.load(sys.stdin);encoded=json.dumps(r,sort_keys=True).lower()
assert not any(value.lower() in encoded for value in filter(None,os.environ["FORBIDDEN"].split("|")))
expected=set(filter(None,os.environ["SOURCES"].split(",")))
db={x["name"]:x for x in r["changes"] if x.get("source")=="database"}
assert set(db)==expected,(set(db),expected)
columns={c for item in db.values() for c in item.get("columns",[])}
assert set(filter(None,os.environ["COLUMNS"].split(","))).issubset(columns),(columns,os.environ["COLUMNS"])
families={x.get("family") for x in r["changes"] if x.get("source")=="astdb"}
assert families==set(filter(None,os.environ["ASTDB"].split(","))),(families,os.environ["ASTDB"])
assert not any(x.get("source")=="file" for x in r["changes"])
assert r["apply_config_pending"] is True
print("discovery sources="+",".join(sorted(db))+" fields="+",".join(sorted(columns))+" AstDB="+(",".join(sorted(families)) or "none")+" values_and_identifiers=excluded apply_pending=true")'
}
begin_case() { case_name="$RUN_TAG-$1"; before=$(observed_at); "$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null; }
cleanup_owned() {
  state=$(fixture state)
  case "$state" in *owned_callback=true*)
    before=$(observed_at); fixture remove >/dev/null; wait_newer "$before"
    if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
    ;;
  esac
  state=$(fixture state)
  case "$state" in *owned_support=true*)
    before=$(observed_at); fixture remove-support >/dev/null; wait_newer "$before"
    if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
    ;;
  esac
}
finish() {
  result=$?; trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ]; then
    if ! cleanup_owned; then echo 'Could not verify owner-only Callback fixture cleanup; inspect only the disposable Docker lab.' >&2; fi
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

wait_clean
fixture ensure-absent
fixture inventory-add

# Create one owned internal destination through Core's authenticated handler.
begin_case support-create
fixture create-support
wait_newer "$before"
if ! actual_astdb=$(wait_exact_observation 'devices,sip,users' 'AMPUSER,CW,DEVICE' 1); then
  echo 'Core support creation never reached exact stable Callback prerequisite evidence.' >&2
  exit 1
fi
assert_report "$case_name" 'devices,sip,users' 'id,description,extension,name' "$actual_astdb" "$EXTENSION|$EXTENSION_NAME|WhatChanged synthetic callback"
if [ "$(needs_refresh)" = 1 ]; then apply_clean; else echo 'Core support destination create did not request Apply Config.' >&2; exit 1; fi
fixture inventory-add

run_callback_case() {
  stage=$1; action=$2; expected_columns=$3; page_stage=$4
  required=1; source_op="$stage"
  begin_case "$stage"
  fixture "$action"
  wait_newer "$before"
  if ! actual_astdb=$(wait_exact_observation callback '' "$required"); then
    echo "Callback $stage never reached exact stable watcher evidence." >&2
    return 1
  fi
  forbidden="$EXTENSION|$EXTENSION_NAME|$CALLBACK_NAME|$CALLBACK_UPDATED|$CALLBACK_DESTINATION|555010|1800555"
  assert_report "$case_name" callback "$expected_columns" "$actual_astdb" "$forbidden"
  if [ -n "$page_stage" ]; then fixture "$page_stage"; fi
  if [ "$(needs_refresh)" = 1 ]; then apply_clean; else echo 'Authenticated Callback form write did not request Apply Config.' >&2; return 1; fi
}
run_callback_case create create 'callback_id,description,callbacknum,destination,deptname,sleep,timeout,callerid' verify-create
fixture inventory-edit
run_callback_case update update 'description,sleep' verify-update
run_callback_case remove remove 'callback_id,description,callbacknum,destination,deptname,sleep,timeout,callerid' verify-remove

# Remove the dependent Callback before deleting its owned support destination.
begin_case support-remove
before=$(observed_at)
fixture remove-support
wait_newer "$before"
if ! actual_astdb=$(wait_exact_observation 'devices,sip,users' 'AMPUSER,CW,DEVICE' 1); then
  echo 'Core support removal never reached exact stable Callback cleanup evidence.' >&2
  exit 1
fi
assert_report "$case_name" 'devices,sip,users' 'id,description,extension,name' "$actual_astdb" "$EXTENSION|$EXTENSION_NAME|$CALLBACK_NAME|$CALLBACK_UPDATED|$CALLBACK_DESTINATION"
if [ "$(needs_refresh)" = 1 ]; then apply_clean; else echo 'Core support destination removal did not request Apply Config.' >&2; exit 1; fi
fixture verify-absent
wait_clean
echo 'Authenticated Callbacks lifecycle passed; all owned fixtures are absent and the watcher is fresh, trusted, and clean.'
