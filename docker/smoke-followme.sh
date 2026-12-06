#!/bin/sh
# Authenticated Follow Me coverage on the fixed disposable FreePBX Docker lab.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
BASE_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
RUN_TAG="followme-4j-$(date +%s)"
EXTENSION=79121
MARKER='WhatChanged 4J Follow Me Target'
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"
case "$BASE_URL" in http://127.0.0.1:8080|http://localhost:8080|http://127.0.0.1:8081|http://localhost:8081) ;; *) echo 'Refusing a URL outside the fixed disposable FreePBX lab endpoint.' >&2; exit 2 ;; esac
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
fixture() { FREEPBX_LAB_URL="$BASE_URL" python3 "$ROOT_DIR/docker/followme-form-fixture.py" "$@"; }
observed_at() { compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])'; }
clean_state='not s["need_reload"] and not any(p.get(k) for p in s.get("database_drift",{}).values() for k in ("added","removed","updated")) and not any((s.get("astdb_drift") or {}).get(k) for k in ("added","removed","updated")) and not s.get("file_drift") and not s.get("voicemail_drift") and s.get("baseline_provenance",{}).get("state")=="trusted"'
wait_for() {
  expression=$1; attempts=0
  while [ "$attempts" -lt 180 ]; do
    if compose exec -T custom-watcher python -c "import json,time;s=json.load(open('/var/lib/pendingchanges-watcher/status.json'));assert $expression" >/dev/null 2>&1; then return 0; fi
    attempts=$((attempts + 1)); sleep 1
  done
  echo 'Timed out waiting for exact Follow Me watcher evidence; state remains unknown.' >&2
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
  expected_sources=$1; expected_families=$2
  attempts=0
  while [ "$attempts" -lt 180 ]; do
    if compose exec -T custom-watcher python - "$expected_sources" "$expected_families" <<'PY' >/dev/null 2>&1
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
      echo "watcher sources=$expected_sources AstDB families=$expected_families"
      return 0
    fi
    attempts=$((attempts + 1)); sleep 1
  done
  echo 'Timed out waiting for exact Follow Me watcher sources and AstDB families.' >&2
  return 1
}
assert_report() {
  case_name=$1; sources=$2; columns=$3; families=$4
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  printf '%s' "$report" | FORBIDDEN="$EXTENSION|$MARKER|15551234567|unowned-recording-id|unowned-destination" \
    EXPECTED_SOURCES="$sources" EXPECTED_COLUMNS="$columns" EXPECTED_FAMILIES="$families" python3 -c '
import json,os,sys
r=json.load(sys.stdin); encoded=json.dumps(r,sort_keys=True).lower()
assert not any(x.lower() in encoded for x in os.environ["FORBIDDEN"].split("|") if x)
expected=set(filter(None,os.environ["EXPECTED_SOURCES"].split(",")))
items=[x for x in r["changes"] if x.get("source")=="database"]
actual={x["name"] for x in items}; assert actual==expected,(actual,expected)
columns={c for item in items for c in item.get("columns",[])}
assert set(filter(None,os.environ["EXPECTED_COLUMNS"].split(","))).issubset(columns),(columns,os.environ["EXPECTED_COLUMNS"])
families={x.get("family") for x in r["changes"] if x.get("source")=="astdb"}
allowed_families=set(filter(None,os.environ["EXPECTED_FAMILIES"].split(",")))
assert families <= allowed_families,(families,allowed_families)
print("discovery sources="+",".join(sorted(actual))+" columns="+",".join(sorted(columns))+" AstDB="+",".join(sorted(families))+"; values and identifiers excluded; apply_pending="+str(r["apply_config_pending"]).lower())
'
}
begin_case() { case_name="$RUN_TAG-$1"; before=$(observed_at); "$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null; }
wait_exact() {
  condition=$1; sources=$2; families=$4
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
  if fixture state 2>/dev/null | grep -q 'owned_extension=true'; then
    before=$(observed_at)
    fixture remove-extension >/dev/null
    wait_newer "$before"
    if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
  fi
}
finish() {
  result=$?; trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ]; then
    if ! cleanup_owned; then echo 'Could not verify owner-only Follow Me cleanup; inspect only the disposable Docker lab.' >&2; fi
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

wait_clean
fixture state | grep -q 'owned_extension=false owned_followme=false'

begin_case extension-create
fixture create-extension
wait_exact "any(s.get('database_drift',{}).get(t,{}).get('added') for t in ('devices','sip','users'))" 'devices,sip,users' 'id,description,extension,name' 'AMPUSER,CW,DEVICE'
assert_report "$case_name" 'devices,sip,users' 'id,description,extension,name' 'AMPUSER,CW,DEVICE'
fixture verify-extension
apply_clean

fixture inspect
begin_case enable-and-list
fixture create
wait_exact "bool(s.get('database_drift',{}).get('findmefollow',{}).get('added')) and any(str(r.get('key','')).startswith('/AMPUSER/') and '/followme/' in str(r.get('key','')) for r in (s.get('astdb_drift') or {}).get('added',[]))" 'findmefollow' 'grpnum,strategy,grptime,grppre,grplist,postdest,needsconf,ringing,pre_ring' 'AMPUSER'
finish_case findmefollow 'grpnum,strategy,grptime,grppre,grplist,postdest,needsconf,ringing,pre_ring' AMPUSER create

begin_case settings-update
fixture update
wait_exact "bool(s.get('database_drift',{}).get('findmefollow',{}).get('updated')) and any('/followme/' in str(r.get('key','')) for r in (s.get('astdb_drift') or {}).get('updated',[]))" 'findmefollow' 'strategy,grptime,pre_ring' 'AMPUSER'
finish_case findmefollow 'strategy,grptime,pre_ring' AMPUSER update

begin_case disable
fixture disable
wait_exact "any('/followme/ddial' in str(r.get('key','')) for kind in ('added','updated','removed') for r in (s.get('astdb_drift') or {}).get(kind,[]))" '' '' 'AMPUSER'
finish_case '' '' AMPUSER disable

begin_case extension-cleanup
fixture remove-extension
wait_exact "all(s.get('database_drift',{}).get(t,{}).get('removed') for t in ('devices','sip','users'))" 'devices,findmefollow,sip,users' 'grpnum,grplist,strategy,extension,name' 'AMPUSER,CW,DEVICE'
assert_report "$case_name" 'devices,findmefollow,sip,users' 'grpnum,grplist,strategy,extension,name' 'AMPUSER,CW,DEVICE'
fixture verify-cleanup
if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
fixture state | grep -q 'owned_extension=false owned_followme=false'
wait_clean
echo 'Authenticated Follow Me lifecycle passed with owned fixture absent and a fresh trusted-clean finish.'
