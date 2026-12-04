#!/bin/sh
# Authenticated Misc Applications and Misc Destinations coverage in the fixed disposable lab.
set -eu

ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
BASE_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
RUN_TAG="misc-4k-$(date +%s)"
EXTENSION=79131
FEATURE_CODE='*879131'
MARKER='WhatChanged 4K'
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"
case "$BASE_URL" in http://127.0.0.1:8080|http://localhost:8080|http://127.0.0.1:8081|http://localhost:8081) ;; *) echo 'Refusing a URL outside the fixed disposable FreePBX lab endpoint.' >&2; exit 2 ;; esac
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
fixture() { FREEPBX_LAB_URL="$BASE_URL" python3 "$ROOT_DIR/docker/misc-form-fixture.py" "$@"; }
observed_at() { compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])'; }
clean_state='not s["need_reload"] and not any(p.get(k) for p in s.get("database_drift",{}).values() for k in ("added","removed","updated")) and not any((s.get("astdb_drift") or {}).get(k) for k in ("added","removed","updated")) and not s.get("file_drift") and not s.get("voicemail_drift") and s.get("baseline_provenance",{}).get("state")=="trusted"'
wait_for() {
  expression=$1; attempts=0
  while [ "$attempts" -lt 180 ]; do
    if compose exec -T custom-watcher python -c "import json,time;s=json.load(open('/var/lib/pendingchanges-watcher/status.json'));assert $expression" >/dev/null 2>&1; then return 0; fi
    attempts=$((attempts + 1)); sleep 1
  done
  echo 'Timed out waiting for exact Misc watcher evidence; state remains unknown.' >&2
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
  compose exec -T custom-watcher python -c 'import json;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));d=s.get("database_drift",{});print(int(bool(s.get("need_reload") or any(any(p.get(k) for k in ("added","removed","updated")) for p in d.values()) or any((s.get("astdb_drift") or {}).get(k) for k in ("added","removed","updated")) or s.get("file_drift") or s.get("voicemail_drift"))))'
}
assert_observation() {
  expected_sources=$1; allowed_families=$2
  attempts=0
  while [ "$attempts" -lt 180 ]; do
    if compose exec -T custom-watcher python - "$expected_sources" "$allowed_families" <<'PY' >/dev/null 2>&1
import json,sys
expected=set(filter(None,sys.argv[1].split(',')))
families=set(filter(None,sys.argv[2].split(',')))
s=json.load(open('/var/lib/pendingchanges-watcher/status.json'))
d=s.get('database_drift',{})
active={name for name,parts in d.items() if any(parts.get(k) for k in ('added','removed','updated'))}
actual_families={str(row.get('key','')).split('/')[1] for kind in ('added','removed','updated') for row in (s.get('astdb_drift') or {}).get(kind,[]) if str(row.get('key','')).startswith('/')}
assert active==expected,(active,expected)
assert actual_families <= families,(actual_families,families)
assert not s.get('file_drift') and not s.get('voicemail_drift')
assert s.get('baseline_provenance',{}).get('state')=='trusted'
PY
    then
      echo "watcher sources=$expected_sources"
      return 0
    fi
    attempts=$((attempts + 1)); sleep 1
  done
  echo 'Timed out waiting for exact Misc source names and bounded AstDB evidence.' >&2
  return 1
}
assert_report() {
  case_name=$1; sources=$2; columns=$3; allowed_families=$4
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  printf '%s' "$report" | FORBIDDEN="$EXTENSION|$FEATURE_CODE|WhatChanged 4K|ext-miscdests|from-internal,|unowned" \
    EXPECTED_SOURCES="$sources" EXPECTED_COLUMNS="$columns" ALLOWED_FAMILIES="$allowed_families" python3 -c '
import json,os,sys
r=json.load(sys.stdin); encoded=json.dumps(r,sort_keys=True).lower()
assert not any(x.lower() in encoded for x in os.environ["FORBIDDEN"].split("|") if x)
expected=set(filter(None,os.environ["EXPECTED_SOURCES"].split(",")))
items=[x for x in r["changes"] if x.get("source")=="database"]
actual={x["name"] for x in items}; assert actual==expected,(actual,expected)
columns={c for item in items for c in item.get("columns",[])}
assert set(filter(None,os.environ["EXPECTED_COLUMNS"].split(","))).issubset(columns),(columns,os.environ["EXPECTED_COLUMNS"])
families={x.get("family") for x in r["changes"] if x.get("source")=="astdb"}
allowed=set(filter(None,os.environ["ALLOWED_FAMILIES"].split(",")))
assert families<=allowed,(families,allowed)
assert r["apply_config_pending"] is True
print("discovery sources="+",".join(sorted(actual))+" columns="+",".join(sorted(columns))+" AstDB="+",".join(sorted(families))+"; values and identifiers excluded; apply_pending=true")
'
}
begin_case() { case_name="$RUN_TAG-$1"; before=$(observed_at); "$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null; }
wait_exact() {
  condition=$1; sources=$2; families=$3
  wait_newer "$before"
  wait_for "$condition"
  assert_observation "$sources" "$families"
}
finish_case() {
  sources=$1; columns=$2; families=$3; page_stage=$4
  assert_report "$case_name" "$sources" "$columns" "$families"
  fixture "verify-$page_stage"
  if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
}
cleanup_owned() {
  state=$(fixture state)
  case "$state" in *owned_application=true*)
    before=$(observed_at); fixture remove-application >/dev/null; wait_newer "$before"
    if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
    ;;
  esac
  case "$state" in *owned_destination=true*)
    before=$(observed_at); fixture remove-destination >/dev/null; wait_newer "$before"
    if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
    ;;
  esac
  state=$(fixture state)
  case "$state" in *owned_extension=true*)
    before=$(observed_at); fixture remove-extension >/dev/null; wait_newer "$before"
    if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
    ;;
  esac
}
finish() {
  result=$?; trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ]; then
    if ! cleanup_owned; then echo 'Could not verify owner-only Misc fixture cleanup; inspect only the disposable Docker lab.' >&2; fi
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

wait_clean
fixture ensure-absent

begin_case extension-create
fixture create-extension
wait_exact "all(s.get('database_drift',{}).get(t,{}).get('added') for t in ('devices','sip','users'))" 'devices,sip,users' 'AMPUSER,CW,DEVICE'
assert_report "$case_name" 'devices,sip,users' 'id,description,extension,name' 'AMPUSER,CW,DEVICE'
fixture verify-extension
apply_clean

fixture inventory
begin_case destination-create
fixture create-destination
wait_exact "bool(s.get('database_drift',{}).get('miscdests',{}).get('added'))" 'miscdests' ''
finish_case miscdests 'id,description,destdial' '' destination-create

begin_case destination-update
fixture update-destination
wait_exact "bool(s.get('database_drift',{}).get('miscdests',{}).get('updated'))" 'miscdests' ''
finish_case miscdests 'description' '' destination-update

begin_case application-create
fixture create-application
wait_exact "bool(s.get('database_drift',{}).get('miscapps',{}).get('added'))" 'miscapps,featurecodes' ''
finish_case miscapps,featurecodes 'miscapps_id,description,ext,dest,modulename,featurename,defaultcode,customcode,enabled' '' application-create

begin_case application-update
fixture update-application
wait_exact "bool(s.get('database_drift',{}).get('miscapps',{}).get('updated'))" 'miscapps,featurecodes' ''
finish_case miscapps,featurecodes 'description,enabled' '' application-update

begin_case application-remove
fixture remove-application
wait_exact "bool(s.get('database_drift',{}).get('miscapps',{}).get('removed'))" 'miscapps,featurecodes' ''
finish_case miscapps,featurecodes 'miscapps_id,description,ext,dest,modulename,featurename,defaultcode,customcode,enabled' '' application-remove

begin_case destination-remove
fixture remove-destination
wait_exact "bool(s.get('database_drift',{}).get('miscdests',{}).get('removed'))" 'miscdests' ''
finish_case miscdests 'id,description,destdial' '' destination-remove

begin_case extension-cleanup
fixture remove-extension
wait_exact "all(s.get('database_drift',{}).get(t,{}).get('removed') for t in ('devices','sip','users'))" 'devices,sip,users' 'AMPUSER,CW,DEVICE'
assert_report "$case_name" 'devices,sip,users' 'id,description,extension,name' 'AMPUSER,CW,DEVICE'
fixture verify-extension-cleanup
if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
fixture state | grep -q 'owned_extension=false owned_destination=false owned_application=false'
wait_clean
echo 'Authenticated Misc Applications and Misc Destinations lifecycle passed with all owned fixtures absent and a fresh trusted-clean finish.'
