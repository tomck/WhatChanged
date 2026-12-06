#!/bin/sh
# Authenticated, owner-guarded metadata-only Local Calendar lifecycle.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
FREEPBX_LAB_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
case "$FREEPBX_LAB_URL" in http://127.0.0.1:8080|http://localhost:8080|http://127.0.0.1:8081|http://localhost:8081) ;; *) echo 'Refusing a URL outside the fixed disposable FreePBX lab endpoint.' >&2; exit 2 ;; esac
export FREEPBX_LAB_URL
FREEPBX_CALENDAR_TOKEN=$(python3 -c 'import secrets;print(secrets.token_hex(5))')
export FREEPBX_CALENDAR_TOKEN
RUN_TAG="calendar-$(date +%s)"
TABLE=kvstore_FreePBX_modules_Calendar

compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
fixture() { FREEPBX_CALENDAR_ACTION=$1 FREEPBX_CALENDAR_STAGE=${2:-} python3 "$ROOT_DIR/docker/calendar-form-fixture.py"; }
observed_at() { compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("observed_at",0))'; }

wait_clean_newer() {
  before=$1
  compose exec -T custom-watcher python - "$before" <<'PY'
import json,sys,time
before=float(sys.argv[1]); path='/var/lib/pendingchanges-watcher/status.json'; previous=before; count=0
for _ in range(240):
 s=json.load(open(path)); d=s.get('database_drift',{})
 dirty=any(any(v.get(k) for k in ('added','removed','updated')) for v in d.values())
 dirty=dirty or any((s.get('astdb_drift') or {}).get(k) for k in ('added','removed','updated'))
 dirty=dirty or bool(s.get('file_drift')) or bool(s.get('voicemail_drift'))
 if s.get('observed_at',0)>previous and time.time()-s.get('observed_at',0)<120 and s.get('baseline_provenance',{}).get('state')=='trusted' and not s.get('need_reload') and not dirty:
  count+=1; previous=s['observed_at']
  if count==2: print('two newer trusted-clean watcher observations confirmed'); break
 time.sleep(1)
else: raise SystemExit('Local Calendar case did not return to two newer trusted-clean observations.')
PY
}

wait_exact() {
  kind=$1; fields=$2; before=$3
  compose exec -T custom-watcher python - "$kind" "$fields" "$before" "$TABLE" <<'PY'
import json,sys,time
kind=sys.argv[1]; expected=set(filter(None,sys.argv[2].split(','))); before=float(sys.argv[3]); table=sys.argv[4]
path='/var/lib/pendingchanges-watcher/status.json'; previous=before; count=0
for _ in range(240):
 s=json.load(open(path)); db=s.get('database_drift',{})
 active={name for name,value in db.items() if any(value.get(k) for k in ('added','removed','updated'))}
 changes=db.get(table,{}) if active=={table} else {}
 found=set()
 if kind!='updated':
  for row in changes.get(kind,[]): found.update(row.keys())
 for row in changes.get('updated',[]): found.update((row.get('fields') or {}).keys())
 ast=s.get('astdb_drift') or {}; files=s.get('file_drift') or {}; voicemail=s.get('voicemail_drift') or []
 exact=active=={table} and found==expected and not any(ast.get(k) for k in ('added','removed','updated')) and not files and not voicemail
 if s.get('observed_at',0)>previous and time.time()-s.get('observed_at',0)<120 and exact and s.get('need_reload') is False and s.get('baseline_provenance',{}).get('state')=='trusted':
  count+=1; previous=s['observed_at']
  if count==2: print('two exact stable Local Calendar observations confirmed'); break
 time.sleep(1)
else: raise SystemExit('Local Calendar watcher evidence was stale or outside its exact source/field set.')
PY
}

assert_discovery() {
  case_name=$1; expected_state=$2; expected_columns=$3
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name" --module calendar)
  printf '%s' "$report" | EXPECT_STATE="$expected_state" EXPECT_COLUMNS="$expected_columns" PRIVATE_TOKEN="$FREEPBX_CALENDAR_TOKEN" python3 -c '
import json,os,sys
r=json.load(sys.stdin); changes=r["changes"]
assert all(set(item)<={"source","name","family","path","state","key_shape","columns","added","removed","updated","excluded_added","excluded_removed"} for item in changes)
db=[item for item in changes if item.get("source")=="database"]
assert len(changes)==1 and len(db)==1 and db[0]["name"]=="kvstore_FreePBX_modules_Calendar",changes
assert db[0].get("state", "") == os.environ["EXPECT_STATE"]
assert db[0].get("columns",[]) == sorted(filter(None,os.environ["EXPECT_COLUMNS"].split(",")))
assert db[0].get("added",0)+db[0].get("removed",0)+db[0].get("updated",0)==1
assert r["apply_config_pending"] is False and r["setting_appeared_immediately_effective"] is True
encoded=json.dumps(r,sort_keys=True)
for private in (os.environ["PRIVATE_TOKEN"],"WhatChanged 4U Local Calendar","Safe calendar description","America/Chicago","private-calendar.invalid","protected hmac-sha256:"):
 assert private not in encoded,private
print("discovery source=local-calendar-metadata fields="+",".join(db[0].get("columns",[]))+" records="+str(db[0].get("added",0)+db[0].get("removed",0)+db[0].get("updated",0))+" AstDB=none files=none pending=false values_and_identifiers=excluded")
'
}

cleanup_owned() {
  state=$(fixture owned-state 2>/dev/null || true)
  case "$state" in
    *owned=yes*)
      before=$(observed_at)
      fixture remove >/dev/null
      fixture ensure-absent
      wait_clean_newer "$before"
      ;;
  esac
}

finish() {
  result=$?; trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ]; then
    cleanup_owned || echo 'Could not verify owner-guarded Local Calendar cleanup in the disposable lab.' >&2
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

wait_clean_newer "$(observed_at)"
fixture ensure-absent
fixture inventory

case_name="$RUN_TAG-create"
before=$(observed_at)
"$ROOT_DIR/docker/coverage-discovery" begin "$case_name" --module calendar >/dev/null
fixture create
wait_exact added 'id,key,val,type,__wc_name,__wc_description,__wc_type,__wc_timezone,__wc_other' "$before"
assert_discovery "$case_name" '' 'key,val,type,id'
fixture verify-page create
fixture verify-feedback

case_name="$RUN_TAG-update"
before=$(observed_at)
"$ROOT_DIR/docker/coverage-discovery" begin "$case_name" --module calendar >/dev/null
fixture update
wait_exact added 'id,key,val,type,__wc_name,__wc_description,__wc_type,__wc_timezone,__wc_other' "$before"
assert_discovery "$case_name" '' 'val'
fixture verify-page update
fixture verify-feedback

case_name="$RUN_TAG-remove"
before=$(observed_at)
"$ROOT_DIR/docker/coverage-discovery" begin "$case_name" --module calendar >/dev/null
fixture remove
assert_discovery "$case_name" '' 'key,val,type,id'
fixture verify-feedback
fixture ensure-absent
fixture verify-page clean
wait_clean_newer "$before"
echo 'Authenticated Local Calendar metadata create/update/remove passed with protected opaque fields and a fresh trusted-clean finish.'
