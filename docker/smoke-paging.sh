#!/bin/sh
# Authenticated Paging coverage in the explicitly disposable FreePBX Docker lab.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
BASE_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
RUN_TAG="paging-form-$(date +%s)"
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"
case "$BASE_URL" in http://127.0.0.1:8080|http://localhost:8080|http://127.0.0.1:8081|http://localhost:8081) ;; *) echo 'Refusing a URL outside the fixed disposable FreePBX lab endpoint.' >&2; exit 2 ;; esac
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
fixture() { FREEPBX_LAB_URL="$BASE_URL" FREEPBX_PAGING_ACTION="$1" python3 "$ROOT_DIR/docker/paging-form-fixture.py"; }
observed_at() { compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])'; }
clean_state='not s["need_reload"] and not any(v.get("added") or v.get("removed") or v.get("updated") for v in s["database_drift"].values()) and not s["astdb_drift"] and not s["file_drift"] and not s.get("voicemail_drift") and s.get("baseline_provenance",{}).get("state")=="trusted"'
wait_for() {
  expression=$1; attempts=0
  while [ "$attempts" -lt 90 ]; do
    if compose exec -T custom-watcher python -c "import json,time;s=json.load(open('/var/lib/pendingchanges-watcher/status.json'));assert $expression" >/dev/null 2>&1; then return 0; fi
    attempts=$((attempts + 1)); sleep 1
  done
  compose exec -T custom-watcher python -c 'import json;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));print("pending="+str(s.get("need_reload"))+" provenance="+str(s.get("baseline_provenance",{}).get("state"))+" tables="+str(len(s.get("database_drift",{}))))'
  echo 'Timed out waiting for a newer trusted Paging watcher observation.' >&2
  return 1
}
wait_newer() { wait_for "s.get('observed_at',0)>$1"; }
wait_clean() { wait_for "$clean_state and time.time()-s.get(\"observed_at\",0)<120"; }
wait_stable_clean() {
  wait_clean
  before=$(observed_at)
  wait_for "s.get('observed_at',0)>$before and $clean_state and time.time()-s.get(\"observed_at\",0)<120"
}
apply_clean() {
  before=$(observed_at); "$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
  wait_for "s.get('observed_at',0)>$before and $clean_state and time.time()-s.get('observed_at',0)<120"
  before=$(observed_at)
  wait_for "s.get('observed_at',0)>$before and $clean_state and time.time()-s.get(\"observed_at\",0)<120"
}
needs_refresh() {
  compose exec -T custom-watcher python -c 'import json;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));d=s.get("database_drift",{});print(int(s.get("need_reload") or any(any(p.get(k) for k in ("added","removed","updated")) for p in d.values()) or any(s.get("astdb_drift",{}).get(k) for k in ("added","removed","updated")) or s.get("file_drift") or s.get("voicemail_drift")))'
}
cleanup_owned() {
  state=$(fixture owned-state)
  case "$state" in
    *owned_group=yes*)
      before=$(observed_at); fixture remove-group >/dev/null; wait_newer "$before"
      if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
      ;;
  esac
  state=$(fixture owned-state)
  case "$state" in
    *owned_extensions=0*) : ;;
    *)
      before=$(observed_at); fixture remove-extensions >/dev/null; wait_newer "$before"
      if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
      ;;
  esac
}
finish() {
  result=$?; trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ]; then
    if ! cleanup_owned; then echo 'Could not verify owner-only Paging fixture cleanup; inspect only the disposable lab.' >&2; fi
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

wait_clean
wait_stable_clean
fixture ensure-absent
fixture inventory

assert_report() {
  case_name=$1; expected_sources=$2; expected_columns=$3; expected_astdb=${4:-}
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  printf '%s' "$report" | FREEBIDDEN='79070|79071|79072|WhatChanged 4M|lab@example.invalid' \
    EXPECTED_SOURCES="$expected_sources" EXPECTED_COLUMNS="$expected_columns" \
    EXPECTED_ASTDB="$expected_astdb" python3 -c '
import json,os,sys
r=json.load(sys.stdin);encoded=json.dumps(r,sort_keys=True)
assert not any(item in encoded for item in os.environ["FREEBIDDEN"].split("|"))
expected=set(filter(None,os.environ["EXPECTED_SOURCES"].split(",")))
items=[item for item in r["changes"] if item.get("source")=="database"]
actual={item.get("name") for item in items}
assert actual==expected,(expected,actual)
actual_astdb={item.get("family") for item in r["changes"] if item.get("source")=="astdb"}
expected_astdb=set(filter(None,os.environ.get("EXPECTED_ASTDB","").split(",")))
assert actual_astdb==expected_astdb,(expected_astdb,actual_astdb)
assert {item.get("source") for item in r["changes"]} <= {"database","astdb"}
columns=set()
for item in items: columns.update(item.get("columns",[]))
assert set(filter(None,os.environ["EXPECTED_COLUMNS"].split(","))).issubset(columns),(columns,os.environ["EXPECTED_COLUMNS"])
assert r["apply_config_pending"] is True
print("discovery sources="+",".join(sorted(expected))+" astdb="+",".join(sorted(expected_astdb))+" columns="+",".join(sorted(columns))+" pending=true identifiers_and_values=excluded")
'
}
assert_watcher() {
  expected=$1
  compose exec -T custom-watcher python - "$expected" <<'PY'
import json,sys
expected=set(filter(None,sys.argv[1].split(',')))
s=json.load(open('/var/lib/pendingchanges-watcher/status.json'))
db=s.get('database_drift',{})
active={name for name,p in db.items() if any(p.get(k) for k in ('added','removed','updated'))}
assert active==expected,(active,expected)
assert not s.get('astdb_drift') and not s.get('file_drift') and not s.get('voicemail_drift')
assert s.get('need_reload') is True
assert s.get('baseline_provenance',{}).get('state')=='trusted'
print('watcher sources='+','.join(sorted(active))+' AstDB=none generated_files=none pending=true')
PY
}
wait_exact_watcher() {
  expected=$1; before=$(observed_at)
  compose exec -T custom-watcher python - "$expected" "$before" <<'PY'
import json,sys,time
expected=set(filter(None,sys.argv[1].split(','))); before=float(sys.argv[2]); path='/var/lib/pendingchanges-watcher/status.json'
for _ in range(90):
 s=json.load(open(path)); db=s.get('database_drift',{})
 active={name for name,p in db.items() if any(p.get(k) for k in ('added','removed','updated'))}
 if s.get('observed_at',0)>before and time.time()-s.get('observed_at',0)<120 and active==expected and s.get('need_reload') and s.get('baseline_provenance',{}).get('state')=='trusted' and not s.get('astdb_drift') and not s.get('file_drift') and not s.get('voicemail_drift'):
  print('second matching watcher observation confirmed'); break
 time.sleep(1)
else: raise SystemExit('Paging sources did not remain exact across a second watcher observation.')
PY
}
wait_exact_core_watcher() {
  before=$(observed_at)
  compose exec -T custom-watcher python - "$before" <<'PY'
import json,sys,time
before=float(sys.argv[1]); path='/var/lib/pendingchanges-watcher/status.json'; expected_db={'devices','sip','users'}; expected_astdb={'AMPUSER','CW','DEVICE'}
for _ in range(90):
 s=json.load(open(path)); db=s.get('database_drift',{})
 active={name for name,p in db.items() if any(p.get(k) for k in ('added','removed','updated'))}
 ast=s.get('astdb_drift') or {}
 families={str(row.get('key','')).split('/')[1] for kind in ('added','removed','updated') for row in ast.get(kind,[]) if str(row.get('key','')).startswith('/')}
 if s.get('observed_at',0)>before and time.time()-s.get('observed_at',0)<120 and active==expected_db and families==expected_astdb and s.get('need_reload') and s.get('baseline_provenance',{}).get('state')=='trusted' and not s.get('file_drift') and not s.get('voicemail_drift'):
  print('second matching Core watcher observation confirmed'); break
 time.sleep(1)
else: raise SystemExit('Core support sources did not remain exact across a second watcher observation.')
PY
}
run_case() {
  suffix=$1; action=$2; expected=$3; columns=$4; page_text=$5
  case_name="$RUN_TAG-$suffix"; before=$(observed_at)
  "$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
  fixture "$action"
  wait_newer "$before"
  wait_exact_watcher "$expected"
  assert_watcher "$expected"
  assert_report "$case_name" "$expected" "$columns"
  FREEPBX_LAB_URL="$BASE_URL" FREEPBX_PAGING_ACTION=verify-page \
    FREEPBX_PAGING_EXPECTED_TEXT="$page_text" python3 "$ROOT_DIR/docker/paging-form-fixture.py"
  if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
}

# Create support destinations only after the pre-existing clean state check.
case_name="$RUN_TAG-support"; before=$(observed_at)
"$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
fixture prepare-extensions
wait_newer "$before"
wait_exact_core_watcher
assert_report "$case_name" 'devices,sip,users' 'id,description,tech,extension,name,keyword,data' 'AMPUSER,CW,DEVICE'
FREEPBX_LAB_URL="$BASE_URL" FREEPBX_PAGING_ACTION=verify-extension-page python3 "$ROOT_DIR/docker/paging-form-fixture.py"
if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
fixture verify-extensions

run_case create create 'paging_config,paging_groups' \
  'page_group,force_page,duplex,description,announcement,volume,page_number,ext' \
  'WhatChanged 4M Paging Group|Paging group name|Member list'
fixture inventory
# The authenticated update changes the readable description and adds only a
# second owned member; all runtime, global, audio, and destination controls
# remain at their original defaults.
run_case update update 'paging_config,paging_groups' \
  'description,page_number,ext' 'WhatChanged 4M Paging Group|WhatChanged 4M Paging Updated|Member list'

case_name="$RUN_TAG-remove-group"; before=$(observed_at)
"$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
fixture remove-group
wait_newer "$before"
wait_exact_watcher 'paging_config,paging_groups'
assert_watcher 'paging_config,paging_groups'
assert_report "$case_name" 'paging_config,paging_groups' 'page_group,force_page,duplex,description,announcement,volume,page_number,ext'
FREEPBX_LAB_URL="$BASE_URL" FREEPBX_PAGING_ACTION=verify-page \
  FREEPBX_PAGING_EXPECTED_TEXT='WhatChanged 4M Paging Updated|Member list' python3 "$ROOT_DIR/docker/paging-form-fixture.py"
if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi

case_name="$RUN_TAG-remove-support"; before=$(observed_at)
"$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
fixture remove-extensions
wait_newer "$before"
wait_exact_core_watcher
assert_report "$case_name" 'devices,sip,users' 'id,description,tech,extension,name,keyword,data' 'AMPUSER,CW,DEVICE'
FREEPBX_LAB_URL="$BASE_URL" FREEPBX_PAGING_ACTION=verify-extension-page python3 "$ROOT_DIR/docker/paging-form-fixture.py"
if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
fixture ensure-absent
wait_clean
ASTETCDIR=$(compose exec -T pbx php -r 'include "/etc/freepbx.conf"; if (isset($amp_conf["ASTETCDIR"])) { echo $amp_conf["ASTETCDIR"]; }' | tr -d '\r\n')
if [ -z "$ASTETCDIR" ]; then echo 'FreePBX did not expose its Asterisk configuration directory.' >&2; exit 1; fi
compose exec -T -e ASTETCDIR="$ASTETCDIR" pbx sh -lc '
  generated="$ASTETCDIR/extensions_additional.conf"
  if [ -f "$generated" ] && grep -Eq "79070|79071|79072" "$generated"; then
    echo "Owned Paging identifiers remain in generated Asterisk configuration." >&2
    exit 1
  fi
  echo "owned_generated_paging_references=0"
'
echo 'Authenticated Paging create/update/remove passed; all owned fixtures are absent at a fresh trusted-clean baseline.'
