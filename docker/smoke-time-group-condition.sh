#!/bin/sh
# Authenticated Time Groups/Conditions coverage on the disposable Docker lab.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
BASE_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
RUN_TAG="time-form-$(date +%s)"
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"
case "$BASE_URL" in http://127.0.0.1:8080|http://localhost:8080|http://127.0.0.1:8081|http://localhost:8081) ;; *) echo 'Refusing a URL outside the fixed disposable FreePBX lab endpoint.' >&2; exit 2 ;; esac
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
fixture() { FREEPBX_LAB_URL="$BASE_URL" python3 "$ROOT_DIR/docker/time-group-condition-fixture.py" "$1"; }
observed_at() { compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])'; }
clean_state='not s["need_reload"] and not any(v.get("added") or v.get("removed") or v.get("updated") for v in s["database_drift"].values()) and not s["astdb_drift"] and not s["file_drift"] and not s.get("voicemail_drift") and s.get("baseline_provenance",{}).get("state")=="trusted"'
wait_for() {
  expression=$1; attempts=0
  while [ "$attempts" -lt 90 ]; do
    if compose exec -T custom-watcher python -c "import json,time;s=json.load(open('/var/lib/pendingchanges-watcher/status.json'));assert $expression" >/dev/null 2>&1; then return 0; fi
    attempts=$((attempts + 1)); sleep 1
  done
  compose exec -T custom-watcher python -c 'import json;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));print("pending="+str(s.get("need_reload"))+" provenance="+str(s.get("baseline_provenance",{}).get("state"))+" active_tables="+str([k for k,v in s.get("database_drift",{}).items() if any(v.get(x) for x in ("added","removed","updated"))]))'
  echo 'Timed out waiting for a newer Time Groups/Conditions watcher observation.' >&2
  return 1
}
wait_clean() { wait_for "$clean_state and time.time()-s.get(\"observed_at\",0)<120"; }
wait_newer() { wait_for "s.get('observed_at',0)>$1"; }
wait_stable_observation() { stable_before=$(observed_at); wait_newer "$stable_before"; }
apply_clean() {
  before=$(observed_at)
  "$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
  wait_for "s.get('observed_at',0)>$before and $clean_state and time.time()-s.get('observed_at',0)<120"
}
needs_refresh() {
  compose exec -T custom-watcher python -c 'import json;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));d=s.get("database_drift",{});print(int(bool(s.get("need_reload") or any(any(p.get(k) for k in ("added","removed","updated")) for p in d.values()) or any(s.get("astdb_drift",{}).get(k) for k in ("added","removed","updated")) or s.get("file_drift") or s.get("voicemail_drift"))))'
}
cleanup_fixture() {
  before=$(observed_at); fixture remove-condition >/dev/null || true; wait_newer "$before"
  if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
  before=$(observed_at); fixture remove-group >/dev/null || true; wait_newer "$before"
  if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
  before=$(observed_at); fixture remove-extensions >/dev/null || true; wait_newer "$before"
  if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
}
finish() {
  result=$?; trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ]; then
    if ! cleanup_fixture; then echo 'Could not verify owner-only Time Group/Condition cleanup; inspect only the disposable Docker lab.' >&2; fi
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

wait_for "($clean_state) and time.time()-s.get('observed_at',0)<120"
fixture ensure-absent
fixture inventory

assert_observation() {
  expected_sources=$1; expected_astdb=${2:-}
  compose exec -T custom-watcher python - "$expected_sources" "$expected_astdb" <<'PY'
import json,sys
expected=set(filter(None,sys.argv[1].split(','))); expected_astdb=set(filter(None,sys.argv[2].split(',')))
s=json.load(open('/var/lib/pendingchanges-watcher/status.json'))
db=s.get('database_drift',{})
active={name for name,parts in db.items() if any(parts.get(k) for k in ('added','removed','updated'))}
ast=s.get('astdb_drift') or {}
families={str(row.get('key','')).split('/')[1] for kind in ('added','updated','removed') for row in ast.get(kind,[]) if str(row.get('key','')).startswith('/')}
assert active==expected,(active,expected)
if expected_astdb==set(("DEVICE",)):
    assert 'DEVICE' in families and families <= {'DEVICE','AMPUSER','CW'},families
else:
    assert expected_astdb.issubset(families) and families-expected_astdb <= {'AMPUSER'},(families,expected_astdb)
    ampuser_rows=[row for kind in ('added','updated','removed') for row in ast.get(kind,[]) if str(row.get('key','')).startswith('/AMPUSER/')]
    allowed_keys={'/AMPUSER/79071/hint','/AMPUSER/79072/hint'}
    assert all(row.get('key') in allowed_keys for row in ampuser_rows), 'Unowned AMPUSER state accompanied the synthetic target form change.'
assert not s.get('file_drift') and not s.get('voicemail_drift')
assert s.get('baseline_provenance',{}).get('state')=='trusted'
print('watcher sources='+','.join(sorted(active))+' AstDB='+','.join(sorted(families))+'; no generated-file drift')
PY
}
assert_report() {
  case_name=$1; expected_sources=$2; expected_columns=$3; expected_astdb=${4:-}
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  pending=$(compose exec -T custom-watcher python -c 'import json;print(int(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("need_reload",False)))')
  printf '%s' "$report" | FORBIDDEN='79071|79072|WhatChanged 4G|lab@example.invalid|NEVER-RENDER|OVERRIDE-PIN' \
    EXPECTED_SOURCES="$expected_sources" EXPECTED_COLUMNS="$expected_columns" EXPECTED_ASTDB="$expected_astdb" \
    EXPECTED_PENDING="$pending" python3 -c '
import json,os,sys
r=json.load(sys.stdin); text=json.dumps(r,sort_keys=True)
assert not any(x.lower() in text.lower() for x in os.environ["FORBIDDEN"].split("|"))
expected=set(filter(None,os.environ["EXPECTED_SOURCES"].split(",")))
items=[x for x in r["changes"] if x.get("source")=="database" and x.get("name") in expected]
actual={x["name"] for x in items}
assert actual==expected,(actual,expected)
columns=set(c for x in items for c in x.get("columns",[]))
assert set(filter(None,os.environ["EXPECTED_COLUMNS"].split(","))).issubset(columns),(columns,os.environ["EXPECTED_COLUMNS"])
families={x.get("family") for x in r["changes"] if x.get("source")=="astdb"}
expected_astdb=set(filter(None,os.environ["EXPECTED_ASTDB"].split(",")))
if expected_astdb==set(("DEVICE",)):
 assert "DEVICE" in families and families <= {"DEVICE","AMPUSER","CW"},families
else:
 assert expected_astdb.issubset(families) and families-expected_astdb <= {"AMPUSER"},(families,expected_astdb)
 assert all("79071" not in str(row) and "79072" not in str(row) for row in r["changes"] if row.get("source")=="astdb")
assert r["apply_config_pending"] is (os.environ["EXPECTED_PENDING"]=="1")
assert r["apply_config_pending"] is True
print("discovery sources="+",".join(sorted(expected))+" columns="+",".join(sorted(columns))+" AstDB="+",".join(sorted(families))+"; values and identifiers excluded")
'
}
case_begin() { case_name="$RUN_TAG-$1"; before=$(observed_at); "$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null; }
finish_change() {
  expected_sources=$1; expected_columns=$2; expected_astdb=${3:-}; page_fields=${4:-}; page_after=${5:-}; stable=${6:-0}
  wait_newer "$before"
  if [ "$stable" = 1 ]; then wait_stable_observation; fi
  assert_observation "$expected_sources" "$expected_astdb"
  assert_report "$case_name" "$expected_sources" "$expected_columns" "$expected_astdb"
  if [ -n "$page_fields" ]; then
    FREEPBX_LAB_URL="$BASE_URL" FREEPBX_TIME_EXPECTED_FIELDS="$page_fields" \
      FREEPBX_TIME_EXPECTED_AFTER="$page_after" python3 "$ROOT_DIR/docker/time-group-condition-fixture.py" verify-changes-page
  fi
  if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
}

# Owner-verified support endpoints are prepared through Core's authenticated handler.
case_begin support-extensions; fixture prepare-extensions
finish_change devices,sip,users 'id,description,extension,name' DEVICE '' '' 1
fixture verify-destinations

# Time Group record and representative form-exposed weekday/time schedule.
case_begin group-create-schedule; fixture add-group
finish_change timegroups_groups,timegroups_details 'id,description,timegroupid,time' '' 'Time Group description|Schedule' '09:00-17:00; Monday–Friday; all days of month; all months'
case_begin group-description; fixture change-group-name
finish_change timegroups_groups,timegroups_details 'id,description,timegroupid,time' '' 'Time Group description' 'WhatChanged 4G Synthetic Time Group Updated'

# Condition creation persists its record and an associated feature-code record.
case_begin condition-create-routing; fixture add-condition
wait_newer "$before"
assert_observation featurecodes,timeconditions TC
assert_report "$case_name" featurecodes,timeconditions 'displayname,time,truegoto,falsegoto' TC
FREEPBX_LAB_URL="$BASE_URL" FREEPBX_TIME_EXPECTED_FIELDS='Time Condition name|Time Group|Destination when matched|Destination when not matched|Time Condition override state' \
  FREEPBX_TIME_EXPECTED_AFTER='Extension 79071' python3 "$ROOT_DIR/docker/time-group-condition-fixture.py" verify-changes-page
wait_for 's.get("need_reload") and any(v.get("added") or v.get("removed") or v.get("updated") for v in s.get("database_drift",{}).values())'
apply_clean

# The licensed module exposes deterministic authenticated override and reset controls.
case_begin override-temporary-matched; fixture override-temporary-matched
fixture assert-override-temporary
wait_newer "$before"; assert_observation '' TC
assert_report "$case_name" '' '' TC
FREEPBX_LAB_URL="$BASE_URL" FREEPBX_TIME_EXPECTED_FIELDS='Time Condition override state' \
  FREEPBX_TIME_EXPECTED_AFTER='Temporary matched' python3 "$ROOT_DIR/docker/time-group-condition-fixture.py" verify-changes-page
if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi

case_begin override-reset
fixture override-reset; fixture assert-override-reset
wait_newer "$before"; assert_observation '' TC
assert_report "$case_name" '' '' TC
FREEPBX_LAB_URL="$BASE_URL" FREEPBX_TIME_EXPECTED_FIELDS='Time Condition override state' \
  FREEPBX_TIME_EXPECTED_AFTER='No override' python3 "$ROOT_DIR/docker/time-group-condition-fixture.py" verify-changes-page
if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi

# Remove dependent condition before its group, then the synthetic destinations.
case_begin condition-remove; fixture remove-condition
finish_change featurecodes,timeconditions 'timeconditions_id,displayname,truegoto,falsegoto' TC 'Time Condition name|Destination when matched|Destination when not matched' 'Extension 79071'
case_begin group-remove; fixture remove-group
finish_change timegroups_groups,timegroups_details 'id,description,timegroupid,time' '' 'Time Group description' 'WhatChanged 4G Synthetic Time Group Updated'
case_begin support-extension-remove; fixture remove-extensions
finish_change devices,sip,users 'id,description,extension,name' DEVICE '' '' 1
fixture ensure-absent
wait_clean
echo 'Authenticated Time Groups/Conditions coverage passed with owned fixtures absent and a trusted-clean finish.'
