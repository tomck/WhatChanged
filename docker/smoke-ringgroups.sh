#!/bin/sh
# Authenticated Ring Groups coverage on the disposable FreePBX Docker lab.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
BASE_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
RUN_TAG="ringgroup-form-$(date +%s)"
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"
case "$BASE_URL" in http://127.0.0.1:8080|http://localhost:8080|http://127.0.0.1:8081|http://localhost:8081) ;; *) echo 'Refusing a URL outside the fixed disposable FreePBX lab endpoint.' >&2; exit 2 ;; esac
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
fixture() {
  FREEPBX_LAB_URL="$BASE_URL" FREEPBX_RINGGROUP_ACTION="$1" \
    python3 "$ROOT_DIR/docker/ringgroup-form-fixture.py"
}
observed_at() {
  compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])'
}
clean_state='not s["need_reload"] and not any(v.get("added") or v.get("removed") or v.get("updated") for v in s["database_drift"].values()) and not s["astdb_drift"] and not s["file_drift"] and not s.get("voicemail_drift") and s.get("baseline_provenance",{}).get("state")=="trusted"'
wait_for() {
  expression=$1
  attempts=0
  while [ "$attempts" -lt 90 ]; do
    if compose exec -T custom-watcher python -c "import json,time;s=json.load(open('/var/lib/pendingchanges-watcher/status.json'));assert $expression" >/dev/null 2>&1; then return 0; fi
    attempts=$((attempts + 1)); sleep 1
  done
  compose exec -T custom-watcher python -c 'import json;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));print("pending="+str(s.get("need_reload"))+" provenance="+str(s.get("baseline_provenance",{}).get("state"))+" tables="+str(len(s.get("database_drift",{}))))'
  echo 'Timed out waiting for a newer Ring Groups watcher observation.' >&2
  return 1
}
wait_clean() { wait_for "$clean_state and time.time()-s.get(\"observed_at\",0)<120"; }
wait_newer() { wait_for "s.get('observed_at',0)>$1"; }
wait_stable_observation() {
  expected_sources=$1; expected_astdb=$2; before=$3
  compose exec -T custom-watcher python - "$expected_sources" "$expected_astdb" "$before" <<'PY'
import json,sys,time
expected=set(filter(None,sys.argv[1].split(',')))
expected_astdb=set(filter(None,sys.argv[2].split(',')))
before=float(sys.argv[3]); previous=before; count=0
path='/var/lib/pendingchanges-watcher/status.json'
for _ in range(180):
 s=json.load(open(path)); observed=float(s.get('observed_at',0))
 db=s.get('database_drift',{})
 active={name for name,parts in db.items() if any(parts.get(k) for k in ('added','removed','updated'))}
 ast=s.get('astdb_drift') or {}
 families={str(row.get('key','')).split('/')[1] for kind in ('added','removed','updated') for row in ast.get(kind,[]) if str(row.get('key','')).startswith('/')}
 exact=(active==expected and expected_astdb.issubset(families) and families-expected_astdb <= {'AMPUSER','RINGGROUP'})
 exact=exact and not s.get('file_drift') and not s.get('voicemail_drift')
 exact=exact and s.get('need_reload') is True and s.get('baseline_provenance',{}).get('state')=='trusted'
 if observed>previous:
  previous=observed
  if exact:
   count+=1
   if count==2:
    print('two exact stable Ring Groups watcher observations confirmed')
    break
  else:
   count=0
 time.sleep(1)
else:
 raise SystemExit('Ring Groups evidence did not settle into two exact stable watcher observations.')
PY
}
apply_clean() {
  before=$(observed_at)
  "$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
  wait_for "s.get('observed_at',0)>$before and $clean_state and time.time()-s.get('observed_at',0)<120"
}
needs_refresh() {
  compose exec -T custom-watcher python -c 'import json;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));d=s.get("database_drift",{});print(int(s.get("need_reload") or any(any(p.get(k) for k in ("added","removed","updated")) for p in d.values()) or any(s.get("astdb_drift",{}).get(k) for k in ("added","removed","updated")) or s.get("file_drift") or s.get("voicemail_drift")))'
}
cleanup_fixture() {
  before=$(observed_at); fixture remove-group >/dev/null; wait_newer "$before"
  if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
  before=$(observed_at); fixture remove-extensions >/dev/null; wait_newer "$before"
  if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
}
finish() {
  result=$?; trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ]; then
    if ! cleanup_fixture; then echo 'Could not verify owner-only Ring Groups fixture cleanup; inspect only the disposable Docker lab.' >&2; fi
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

wait_for "($clean_state) and time.time()-s.get('observed_at',0)<120"
fixture ensure-absent
fixture inventory

# Build only two owned destinations through Core's authenticated quick-create handler.
before=$(observed_at); case_name="$RUN_TAG-support-extensions"
"$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
fixture prepare-extensions
wait_newer "$before"
support_report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
printf '%s' "$support_report" | FORBIDDEN='79060|79061|79062|WhatChanged 4F|lab@example.invalid' python3 -c '
import json,os,sys
r=json.load(sys.stdin);e=json.dumps(r,sort_keys=True)
assert not any(x in e for x in os.environ["FORBIDDEN"].split("|"))
assert r["apply_config_pending"]
print("synthetic Ring Group destinations remained anonymized")
'
apply_clean
fixture verify-destinations

assert_report() {
  case_name=$1; expected_sources=$2; expected_columns=$3; expected_astdb=${4:-}
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  pending=$(compose exec -T custom-watcher python -c 'import json;print(int(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("need_reload",False)))')
  printf '%s' "$report" | FORBIDDEN='79060|79061|79062|WhatChanged 4F|lab@example.invalid|5558675309' \
    EXPECTED_SOURCES="$expected_sources" EXPECTED_COLUMNS="$expected_columns" \
    EXPECTED_ASTDB="$expected_astdb" EXPECTED_PENDING="$pending" python3 -c '
import json,os,sys
r=json.load(sys.stdin);encoded=json.dumps(r,sort_keys=True)
assert not any(part in encoded for part in os.environ["FORBIDDEN"].split("|"))
expected=set(filter(None,os.environ["EXPECTED_SOURCES"].split(",")))
items=[c for c in r["changes"] if c.get("source")=="database" and c.get("name") in expected]
assert {c["name"] for c in items}==expected,(expected,{c.get("name") for c in items})
columns=set()
for item in items: columns.update(item.get("columns",[]))
assert set(filter(None,os.environ["EXPECTED_COLUMNS"].split(","))).issubset(columns),(columns,os.environ["EXPECTED_COLUMNS"])
astdb={c.get("family") for c in r["changes"] if c.get("source")=="astdb"}
expected_astdb=set(filter(None,os.environ["EXPECTED_ASTDB"].split(",")))
assert expected_astdb.issubset(astdb),(astdb,expected_astdb)
assert astdb-expected_astdb <= {"AMPUSER", "RINGGROUP"},astdb-expected_astdb
assert r["apply_config_pending"] is (os.environ["EXPECTED_PENDING"]=="1")
print("discovery sources="+",".join(sorted(expected))+" columns="+",".join(sorted(columns))+" astdb="+",".join(sorted(astdb))+" additional_bounded_family="+",".join(sorted(astdb-expected_astdb))+" apply_config_pending="+str(r["apply_config_pending"]).lower()+" identifiers_and_values=excluded")
'
}

assert_observation() {
  expected_sources=$1; expected_astdb=${2:-}
  compose exec -T custom-watcher python - "$expected_sources" "$expected_astdb" <<'PY'
import json,sys
expected=set(filter(None,sys.argv[1].split(','))); expected_astdb=set(filter(None,sys.argv[2].split(',')))
s=json.load(open('/var/lib/pendingchanges-watcher/status.json'))
db=s.get('database_drift',{})
active={name for name,parts in db.items() if any(parts.get(k) for k in ('added','removed','updated'))}
ast=s.get('astdb_drift') or {}
families={str(row.get('key','')).split('/')[1] for kind in ('added','removed','updated') for row in ast.get(kind,[]) if str(row.get('key','')).startswith('/')}
assert active==expected,(active,expected)
assert expected_astdb.issubset(families),(families,expected_astdb)
assert families-expected_astdb <= {'AMPUSER', 'RINGGROUP'},families-expected_astdb
assert not s.get('file_drift') and not s.get('voicemail_drift')
assert s.get('baseline_provenance',{}).get('state')=='trusted'
print('watcher Ring Groups sources='+','.join(sorted(active))+' AstDB='+','.join(sorted(families))+' additional_bounded_family='+','.join(sorted(families-expected_astdb)))
PY
}

run_change() {
  suffix=$1; group=$2; sources=$3; columns=$4; page_fields=$5; expected_after=$6; astdb=${7:-}
  case_name="$RUN_TAG-$suffix"; before=$(observed_at)
  "$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
  FREEPBX_LAB_URL="$BASE_URL" FREEPBX_RINGGROUP_ACTION=change-group \
    FREEPBX_RINGGROUP_GROUP="$group" python3 "$ROOT_DIR/docker/ringgroup-form-fixture.py"
  wait_newer "$before"
  if [ "$group" = callerid ]; then
    # The form updates AstDB immediately. A watcher pass can land between the
    # handler's delete/recreate operations, so do not validate presentation
    # against that transient sample. Require the final, authenticated readback
    # value before asserting the semantic diff.
    wait_for "any(row.get('key')=='/RINGGROUP/79060/changecid' and ((row.get('fields',{}).get('value',{}).get('after')=='did') or row.get('value')=='did') for kind in ('added','updated') for row in (s.get('astdb_drift') or {}).get(kind,[]))"
  fi
  wait_stable_observation "$sources" "$astdb" "$before"
  assert_observation "$sources" "$astdb"
  assert_report "$case_name" "$sources" "$columns" "$astdb"
  FREEPBX_LAB_URL="$BASE_URL" FREEPBX_RINGGROUP_ACTION=verify-page \
    FREEPBX_RINGGROUP_EXPECTED_FIELDS="$page_fields" \
    FREEPBX_RINGGROUP_EXPECTED_AFTER="$expected_after" \
    python3 "$ROOT_DIR/docker/ringgroup-form-fixture.py"
  pending=$(compose exec -T custom-watcher python -c 'import json;print(int(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("need_reload",False)))')
  if [ "$pending" = 1 ]; then apply_clean; else wait_clean; fi
}

case_name="$RUN_TAG-create"; before=$(observed_at)
"$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
FREEPBX_LAB_URL="$BASE_URL" FREEPBX_RINGGROUP_ACTION=add-group python3 "$ROOT_DIR/docker/ringgroup-form-fixture.py"
wait_stable_observation ringgroups RINGGROUP "$before"; assert_observation ringgroups RINGGROUP
assert_report "$case_name" ringgroups 'grpnum,description,strategy,grptime,grplist' RINGGROUP
FREEPBX_LAB_URL="$BASE_URL" FREEPBX_RINGGROUP_ACTION=verify-page \
  FREEPBX_RINGGROUP_EXPECTED_FIELDS='Ring Group name|Ring strategy|Ring time|Extension order|Failover destination' \
  FREEPBX_RINGGROUP_EXPECTED_AFTER='Extensions 79061' python3 "$ROOT_DIR/docker/ringgroup-form-fixture.py"
apply_clean

run_change name name ringgroups description 'Ring Group name' 'WhatChanged 4F RG Updated'
run_change members members ringgroups grplist 'Extension order' 'Extensions 79062'
run_change routing routing ringgroups 'strategy,grptime,grppre,cwignore' 'Ring strategy|Ring time|Caller ID name prefix|Call waiting' 'Hunt'
run_change failover failover ringgroups postdest 'Failover destination' 'Extension 79062'
run_change caller-id callerid '' '' 'Caller ID mode' 'Use Dialed Number' RINGGROUP

case_name="$RUN_TAG-remove"; before=$(observed_at)
"$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
fixture remove-group
wait_stable_observation ringgroups RINGGROUP "$before"; assert_observation ringgroups RINGGROUP
assert_report "$case_name" ringgroups grpnum,description,grplist,strategy,grptime RINGGROUP
apply_clean

before=$(observed_at); fixture remove-extensions; wait_newer "$before"
pending=$(compose exec -T custom-watcher python -c 'import json;print(int(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("need_reload",False)))')
if [ "$pending" = 1 ]; then apply_clean; else wait_clean; fi
fixture ensure-absent
wait_clean
echo 'Authenticated Ring Groups lifecycle passed with owned fixtures absent and a trusted-clean finish.'
