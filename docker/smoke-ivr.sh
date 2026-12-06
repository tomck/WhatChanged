#!/bin/sh
# Authenticated IVR coverage on the fixed disposable FreePBX Docker lab.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
BASE_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
RUN_TAG="ivr-form-$(date +%s)"
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"
case "$BASE_URL" in http://127.0.0.1:8080|http://localhost:8080|http://127.0.0.1:8081|http://localhost:8081) ;; *) echo 'Refusing a URL outside the fixed disposable FreePBX lab endpoint.' >&2; exit 2 ;; esac
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
fixture() { FREEPBX_LAB_URL="$BASE_URL" python3 "$ROOT_DIR/docker/ivr-form-fixture.py" "$@"; }
observed_at() { compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])'; }
clean_state='not s["need_reload"] and not any(v.get("added") or v.get("removed") or v.get("updated") for v in s["database_drift"].values()) and not s["astdb_drift"] and not s["file_drift"] and not s.get("voicemail_drift") and s.get("baseline_provenance",{}).get("state")=="trusted"'
wait_for() {
  expression=$1; attempts=0
  while [ "$attempts" -lt 180 ]; do
    if compose exec -T custom-watcher python -c "import json,time;s=json.load(open('/var/lib/pendingchanges-watcher/status.json'));assert $expression" >/dev/null 2>&1; then return 0; fi
    attempts=$((attempts + 1)); sleep 1
  done
  compose exec -T custom-watcher python -c 'import json,time;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));print("age="+str(int(time.time()-s.get("observed_at",0)))+" pending="+str(s.get("need_reload"))+" provenance="+str(s.get("baseline_provenance",{}).get("state")))'
  echo 'Timed out waiting for a fresh IVR watcher observation; final state remains unknown.' >&2
  return 1
}
wait_clean() { wait_for "$clean_state and time.time()-s.get(\"observed_at\",0)<120"; }
wait_newer() { wait_for "s.get('observed_at',0)>$1"; }
apply_clean() {
  before=$(observed_at)
  "$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
  wait_for "s.get('observed_at',0)>$before and $clean_state and time.time()-s.get('observed_at',0)<120"
}
needs_refresh() {
  compose exec -T custom-watcher python -c 'import json;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));d=s.get("database_drift",{});print(int(bool(s.get("need_reload") or any(any(p.get(k) for k in ("added","removed","updated")) for p in d.values()) or any(s.get("astdb_drift",{}).get(k) for k in ("added","removed","updated")) or s.get("file_drift") or s.get("voicemail_drift"))))'
}
assert_report() {
  case_name=$1; expected_sources=$2; expected_columns=$3; allowed_astdb=${4:-}
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  printf '%s' "$report" | FORBIDDEN='79081|79082|79083|WhatChanged 4H|lab@example.invalid|5558675309' \
    EXPECTED_SOURCES="$expected_sources" EXPECTED_COLUMNS="$expected_columns" ALLOWED_ASTDB="$allowed_astdb" python3 -c '
import json,os,sys
r=json.load(sys.stdin); text=json.dumps(r,sort_keys=True)
assert not any(x.lower() in text.lower() for x in os.environ["FORBIDDEN"].split("|"))
expected=set(filter(None,os.environ["EXPECTED_SOURCES"].split(",")))
items=[x for x in r["changes"] if x.get("source")=="database" and x.get("name") in expected]
actual={x["name"] for x in items}; assert actual==expected,(actual,expected)
families={x.get("family") for x in r["changes"] if x.get("source")=="astdb"}
allowed=set(filter(None,os.environ["ALLOWED_ASTDB"].split(","))); assert families <= allowed,(families,allowed)
columns=set(c for x in items for c in x.get("columns",[]))
assert set(filter(None,os.environ["EXPECTED_COLUMNS"].split(","))).issubset(columns),(columns,os.environ["EXPECTED_COLUMNS"])
assert r["apply_config_pending"] is True
print("discovery sources="+",".join(sorted(actual))+" columns="+",".join(sorted(columns))+"; values and identifiers excluded")
'
}
begin_case() { case_name="$RUN_TAG-$1"; before=$(observed_at); "$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null; }
finish_case() {
  sources=$1; columns=$2; page_args=${3:-}
  wait_newer "$before"
  assert_report "$case_name" "$sources" "$columns"
  if [ -n "$page_args" ]; then
    # This is a fixed synthetic evidence assertion; keep its label bundle intact.
    fixture verify-page "$page_args"
  fi
  if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
}
cleanup_fixture() {
  before=$(observed_at); fixture remove-ivr >/dev/null; wait_newer "$before"
  if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
  before=$(observed_at); fixture remove-extensions >/dev/null; wait_newer "$before"
  if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
}
finish() {
  result=$?; trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ]; then
    if ! cleanup_fixture; then echo 'Could not verify owned IVR cleanup; inspect only the disposable Docker lab.' >&2; fi
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

wait_for "($clean_state) and time.time()-s.get('observed_at',0)<120"
fixture ensure-absent
fixture inventory

begin_case support-extensions
fixture prepare-extensions
wait_newer "$before"
assert_report "$case_name" 'devices,sip,users' 'id,description,extension,name' 'AMPUSER,CW,DEVICE'
if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi

begin_case ivr-create
fixture create-ivr
wait_for "s.get('observed_at',0)>$before and any({'name','description','timeout_time','invalid_loops','timeout_loops'}.issubset(set(row)) for row in s.get('database_drift',{}).get('ivr_details',{}).get('added',[]))"
finish_case ivr_details 'name,description,timeout_time,invalid_loops,timeout_loops' 'WhatChanged 4H Synthetic IVR|IVR name|Digit timeout|Invalid retries'

begin_case menu-entry-routing
fixture menu-route
wait_for "s.get('observed_at',0)>$before and any({'selection','dest','ivr_ret'}.issubset(set(row)) for row in s.get('database_drift',{}).get('ivr_entries',{}).get('added',[]))"
finish_case ivr_entries 'selection,dest,ivr_ret' 'IVR menu entry 7|Digit or entry|Destination|Extension 79082'

begin_case ivr-name-description
fixture rename
wait_for "s.get('observed_at',0)>$before and any({'name','description'}.issubset(set(row.get('fields',{}))) for row in s.get('database_drift',{}).get('ivr_details',{}).get('updated',[]))"
finish_case ivr_details 'name,description' 'WhatChanged 4H Synthetic IVR Updated|IVR description'

begin_case retries-and-timing
fixture control:timeout_time:8
fixture control:invalid_loops:2
fixture control:timeout_loops:2
wait_for "s.get('observed_at',0)>$before and any({'timeout_time','invalid_loops','timeout_loops'}.issubset(set(row.get('fields',{}))) for row in s.get('database_drift',{}).get('ivr_details',{}).get('updated',[]))"
finish_case ivr_details 'timeout_time,invalid_loops,timeout_loops' 'Digit timeout|Invalid retries|Timeout retries|8|2'

begin_case destinations-and-direct-dial
fixture route-destinations
wait_for "s.get('observed_at',0)>$before and any({'invalid_destination','timeout_destination'}.issubset(set(row.get('fields',{}))) for row in s.get('database_drift',{}).get('ivr_details',{}).get('updated',[]))"
finish_case ivr_details 'invalid_destination,timeout_destination' 'Invalid destination|Timeout destination|Extension 79083'

begin_case ivr-remove
fixture remove-ivr
wait_for "s.get('observed_at',0)>$before and all(s.get('database_drift',{}).get(table,{}).get('removed') for table in ('ivr_details','ivr_entries'))"
finish_case ivr_details,ivr_entries 'name,description,selection,dest,ivr_ret' ''

begin_case support-extension-remove
fixture remove-extensions
wait_newer "$before"
assert_report "$case_name" 'devices,sip,users' 'id,description,extension,name' 'AMPUSER,CW,DEVICE'
fixture ensure-absent-after
if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
echo 'Authenticated IVR form coverage passed with owned fixtures absent and a fresh trusted-clean finish.'
