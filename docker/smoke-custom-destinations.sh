#!/bin/sh
# Authenticated, owner-guarded Custom Destinations lifecycle in the Docker lab.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
FREEPBX_LAB_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
case "$FREEPBX_LAB_URL" in http://127.0.0.1:8080|http://localhost:8080|http://127.0.0.1:8081|http://localhost:8081) ;; *) echo 'Refusing a URL outside the fixed disposable FreePBX lab endpoint.' >&2; exit 2 ;; esac
export FREEPBX_LAB_URL
FREEPBX_CUSTOMDEST_TOKEN=$(python3 -c 'import secrets;print(secrets.token_hex(5))')
export FREEPBX_CUSTOMDEST_TOKEN
RUN_TAG="customdest-$(date +%s)"
TABLE=kvstore_FreePBX_modules_Customappsreg

compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
fixture() {
  action=$1; shift
  case "$action" in
    verify-page) FREEPBX_CUSTOMDEST_ACTION=$action FREEPBX_CUSTOMDEST_STAGE=${1:-} python3 "$ROOT_DIR/docker/customdest-form-fixture.py" ;;
    *) FREEPBX_CUSTOMDEST_ACTION=$action python3 "$ROOT_DIR/docker/customdest-form-fixture.py" ;;
  esac
}
observed_at() {
  compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("observed_at",0))'
}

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
  if count==2:
   print('two newer trusted-clean watcher observations confirmed'); break
 time.sleep(1)
else: raise SystemExit('Custom Destinations case did not return to two newer trusted-clean observations.')
PY
}

wait_initial_clean() { before=$(observed_at); wait_clean_newer "$before"; }

wait_exact_pending() {
  kind=$1; expected_fields=$2; before=$3
  compose exec -T custom-watcher python - "$kind" "$expected_fields" "$before" "$TABLE" <<'PY'
import json,sys,time
kind=sys.argv[1]; expected=set(filter(None,sys.argv[2].split(','))); before=float(sys.argv[3]); table=sys.argv[4]
path='/var/lib/pendingchanges-watcher/status.json'; previous=before; count=0
for _ in range(240):
 s=json.load(open(path)); db=s.get('database_drift',{})
 active={name for name,value in db.items() if any(value.get(k) for k in ('added','removed','updated'))}
 fields=set()
 if active=={table}:
  changes=db[table]
  if kind!='updated':
   for row in changes.get(kind,[]): fields.update(row.keys())
  for row in changes.get('updated',[]): fields.update((row.get('fields') or {}).keys())
 exact=active=={table} and fields==expected
 ast=s.get('astdb_drift') or {}; ast_dirty=any(ast.get(k) for k in ('added','removed','updated'))
 files=s.get('file_drift') or {}; voicemail=s.get('voicemail_drift') or []
 if s.get('observed_at',0)>previous and time.time()-s.get('observed_at',0)<120 and exact and not ast_dirty and not files and not voicemail and s.get('need_reload') is True and s.get('baseline_provenance',{}).get('state')=='trusted':
  count+=1; previous=s['observed_at']
  if count==2:
   print('two exact stable pending watcher observations confirmed: one bounded table, expected field names, no AstDB/file drift'); break
 time.sleep(1)
else: raise SystemExit('Custom Destinations watcher evidence was stale or outside its exact bounded source/field set.')
PY
}

assert_discovery() {
  case_name=$1; expect_db=$2; expect_fields=$3; expect_file=$4; expect_pending=$5
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name" --module customappsreg)
  printf '%s' "$report" | EXPECT_DB="$expect_db" EXPECT_FIELDS="$expect_fields" EXPECT_FILE="$expect_file" EXPECT_PENDING="$expect_pending" PRIVATE_TOKEN="$FREEPBX_CUSTOMDEST_TOKEN" python3 -c '
import json,os,sys
r=json.load(sys.stdin); changes=r["changes"]
allowed={"source","name","family","path","state","key_shape","columns","added","removed","updated","excluded_added","excluded_removed"}
assert all(set(item)<=allowed for item in changes)
db={item["name"] for item in changes if item.get("source")=="database"}
fields={column for item in changes if item.get("source")=="database" for column in item.get("columns",[])}
files={item["path"] for item in changes if item.get("source")=="file"}
ast={item["family"] for item in changes if item.get("source")=="astdb"}
assert db==set(filter(None,os.environ["EXPECT_DB"].split(","))),(db,os.environ["EXPECT_DB"])
assert fields==set(filter(None,os.environ["EXPECT_FIELDS"].split(","))),(fields,os.environ["EXPECT_FIELDS"])
assert files==set(filter(None,os.environ["EXPECT_FILE"].split(","))),(files,os.environ["EXPECT_FILE"])
assert not ast,ast
assert r["apply_config_pending"] is (os.environ["EXPECT_PENDING"]=="true")
encoded=json.dumps(r,sort_keys=True)
for private in (os.environ["PRIVATE_TOKEN"],"WhatChanged 4T Custom Destination","wc4t_sink_","protected hmac-sha256:"):
 assert private not in encoded,private
print("discovery database="+",".join(sorted(db))+" fields="+",".join(sorted(fields))+" generated="+",".join(sorted(files))+" AstDB=none pending="+str(r["apply_config_pending"]).lower()+" identifiers_and_values=excluded")
'
}

apply_and_verify() {
  case_name=$1; expected_file=$2
  before=$(observed_at)
  "$ROOT_DIR/docker/coverage-discovery" begin "$case_name" --module customappsreg >/dev/null
  "$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
  wait_clean_newer "$before"
  assert_discovery "$case_name" '' '' "$expected_file" false
}

needs_refresh() {
  compose exec -T custom-watcher python -c 'import json;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));d=s.get("database_drift",{});print(int(bool(s.get("need_reload") or any(any(v.get(k) for k in ("added","removed","updated")) for v in d.values()) or any((s.get("astdb_drift") or {}).get(k) for k in ("added","removed","updated")) or s.get("file_drift") or s.get("voicemail_drift"))))'
}

has_customdest_drift() {
  compose exec -T custom-watcher python - "$TABLE" <<'PY'
import json,sys
s=json.load(open('/var/lib/pendingchanges-watcher/status.json'))
d=s.get('database_drift',{}).get(sys.argv[1],{})
print(int(any(d.get(k) for k in ('added','removed','updated'))))
PY
}

cleanup_owned() {
  state=$(fixture owned-state 2>/dev/null || true)
  case "$state" in
    *owned=yes*)
      before=$(observed_at)
      fixture remove >/dev/null
      if [ "$(needs_refresh)" = 1 ]; then
        if [ "$(has_customdest_drift)" = 1 ]; then
          wait_exact_pending removed 'id,key,val,type,__wc_description,__wc_return,__wc_target,__wc_dest,__wc_notes' "$before"
          apply_and_verify "$RUN_TAG-cleanup-apply" 'generated/extensions_additional.conf'
        else
          apply_and_verify "$RUN_TAG-cleanup-apply" ''
        fi
      else
        wait_clean_newer "$before"
      fi
      ;;
  esac
}

finish() {
  result=$?; trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ]; then
    if ! cleanup_owned; then echo 'Could not verify owner-guarded Custom Destination cleanup in the disposable lab.' >&2; fi
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

wait_initial_clean
fixture ensure-absent
fixture inventory

case_name="$RUN_TAG-create"
before=$(observed_at)
"$ROOT_DIR/docker/coverage-discovery" begin "$case_name" --module customappsreg >/dev/null
fixture create
wait_exact_pending added 'id,key,val,type,__wc_description,__wc_return,__wc_target,__wc_dest,__wc_notes' "$before"
assert_discovery "$case_name" "$TABLE" 'key,val,type,id' '' true
fixture verify-page create
fixture verify-feedback
apply_and_verify "$RUN_TAG-create-apply" 'generated/extensions_additional.conf'

case_name="$RUN_TAG-update"
before=$(observed_at)
"$ROOT_DIR/docker/coverage-discovery" begin "$case_name" --module customappsreg >/dev/null
fixture update
wait_exact_pending updated '__wc_description' "$before"
assert_discovery "$case_name" "$TABLE" 'key,val,type,id' '' true
fixture verify-page update
fixture verify-feedback
apply_and_verify "$RUN_TAG-update-apply" 'generated/extensions_additional.conf'

case_name="$RUN_TAG-remove"
before=$(observed_at)
"$ROOT_DIR/docker/coverage-discovery" begin "$case_name" --module customappsreg >/dev/null
fixture remove
wait_exact_pending removed 'id,key,val,type,__wc_description,__wc_return,__wc_target,__wc_dest,__wc_notes' "$before"
assert_discovery "$case_name" "$TABLE" 'key,val,type,id' '' true
fixture verify-page remove
fixture verify-feedback
apply_and_verify "$RUN_TAG-remove-apply" 'generated/extensions_additional.conf'
fixture ensure-absent
fixture verify-generated-absent
fixture verify-page clean
echo 'Authenticated Custom Destination create/update/remove passed with protected targets, exact database/file discovery, and a fresh trusted-clean finish.'
